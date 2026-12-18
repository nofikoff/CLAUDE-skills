"""Contract tests of githooks/leakscan.py; the contract is githooks/README.md.

Temporary repositories and synthetic values only. Every case that finds something also asserts that the
matched value reaches neither stdout nor stderr (githooks/README.md §Output).
"""
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "leakscan.py"

NAME = "acmecorp"
STEM = "Зорин"
DENYLIST = (
    "# synthetic denylist: regex<TAB>alias<TAB>class\n"
    "\n"
    "(?<![A-Za-z0-9])acmecorp(?![A-Za-z0-9])\twork-acme\temployer\n"
    "Зорин\tcolleague\tpersonal\n"
    "(?<![A-Za-z0-9])name(?![A-Za-z0-9])\twork-name\temployer\n"
)
# A key value gitleaks has no rule for: no keyword, no known prefix, low entropy.
SECRET = "syntheticvalue0042probe"
SHORT = "shortval42"
ZERO = "0" * 40


def clean_env(**extra):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("LEAKSCAN_", "GIT_"))}
    env.update(
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_AUTHOR_NAME="Test Author",
        GIT_AUTHOR_EMAIL="author@example.org",
        GIT_COMMITTER_NAME="Test Author",
        GIT_COMMITTER_EMAIL="author@example.org",
    )
    env.update(extra)
    return env


class RepoCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="leakscan-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.env = clean_env()
        self.repo = self.tmp / "repo"
        self.git("init", "-q", "-b", "main", str(self.repo), cwd=self.tmp)
        self.write("README.txt", "base\n")
        self.commit("base")
        self.denylist = self.tmp / "denylist.tsv"
        self.denylist.write_text(DENYLIST, encoding="utf-8")

    def git(self, *args, cwd=None, env=None):
        p = subprocess.run(["git", *args], cwd=str(cwd or self.repo), env=env or self.env,
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout.strip()

    def write(self, rel, text):
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", message)
        return self.git("rev-parse", "HEAD")

    def scan(self, *args, env=None, stdin=None, cwd=None):
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=str(cwd or self.repo),
                              env=env or self.env, input=stdin, capture_output=True, text=True,
                              encoding="utf-8", timeout=60)

    def staged(self, *extra, env=None):
        return self.scan("staged", "--denylist", str(self.denylist), *extra, env=env)

    def assertNoValue(self, p, *values):
        for value in values or (NAME, STEM, SECRET):
            self.assertNotIn(value, p.stdout + p.stderr)

    def assertSummary(self, p, matches, places):
        self.assertEqual(p.stdout.strip().splitlines()[-1], f"leakscan: {matches} matches in {places} places")


class StagedContentTest(RepoCase):
    def test_added_line_reports_path_line_class_alias(self):
        self.write("notes.md", "one\ntwo\n")
        self.commit("notes")
        self.write("notes.md", "one\ntwo\ncall acmecorp support\n")
        self.git("add", "-A")
        p = self.staged()
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("notes.md:3: employer → work-acme", p.stdout)
        self.assertSummary(p, 1, 1)
        self.assertNoValue(p)

    def test_removed_line_is_not_a_match(self):
        self.write("notes.md", "keep\nacmecorp here\n")
        self.commit("old")
        self.write("notes.md", "keep\n")
        self.git("add", "-A")
        p = self.staged()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertNoValue(p)

    def test_latin_boundary_counts_underscore_as_boundary(self):
        self.write("q.sql", "select * from name_table\n")
        self.git("add", "-A")
        p = self.staged()
        self.assertEqual(p.returncode, 1)
        self.assertIn("q.sql:1: employer → work-name", p.stdout)

    def test_latin_boundary_skips_name_inside_a_word(self):
        self.write("q.txt", "rename the file\n")
        self.git("add", "-A")
        p = self.staged()
        self.assertEqual(p.returncode, 0, p.stdout)

    def test_cyrillic_stem_matches_oblique_case(self):
        self.write("letter.md", "написал Зорину вчера\n")
        self.git("add", "-A")
        p = self.staged()
        self.assertEqual(p.returncode, 1)
        self.assertIn("letter.md:1: personal → colleague", p.stdout)
        self.assertNoValue(p)

    def test_path_with_space_and_cyrillic_is_parsed_from_the_patch(self):
        self.write("папка/a b.txt", "x\nacmecorp\n")
        self.git("add", "-A")
        p = self.staged()
        self.assertEqual(p.returncode, 1)
        self.assertIn("папка/a b.txt:2: employer → work-acme", p.stdout)

    def test_renamed_file_reports_only_added_lines_under_new_path(self):
        self.write("old.txt", "".join(f"line {i}\n" for i in range(20)))
        self.commit("old")
        self.git("mv", "old.txt", "new.txt")
        self.write("new.txt", "".join(f"line {i}\n" for i in range(20)) + "acmecorp\n")
        self.git("add", "-A")
        p = self.staged()
        self.assertEqual(p.returncode, 1)
        self.assertIn("new.txt:21: employer → work-acme", p.stdout)
        self.assertSummary(p, 1, 1)


class StagedPathTest(RepoCase):
    def test_added_path_is_masked_in_the_output(self):
        self.write("notes/acmecorp-notes.md", "clean\n")
        self.git("add", "-A")
        p = self.staged()
        self.assertEqual(p.returncode, 1)
        self.assertIn("notes/<work-acme>-notes.md: path: employer → work-acme", p.stdout)
        self.assertNoValue(p)

    def test_content_line_of_a_matching_path_is_masked_too(self):
        self.write("acmecorp.md", "acmecorp\n")
        self.git("add", "-A")
        p = self.staged()
        self.assertEqual(p.returncode, 1)
        self.assertIn("<work-acme>.md:1: employer → work-acme", p.stdout)
        self.assertSummary(p, 2, 1)
        self.assertNoValue(p)

    def test_path_inside_private_is_refused_without_a_denylist(self):
        self.write("private/notes.md", "clean\n")
        self.git("add", "-f", "private/notes.md")
        p = self.scan("staged", "--denylist", str(self.tmp / "absent.tsv"))
        self.assertEqual(p.returncode, 1)
        self.assertIn("private/notes.md: path: private", p.stdout)

    def test_symlink_into_private_is_refused(self):
        (self.repo / "skills").mkdir()
        os.symlink("../private/skills/x", str(self.repo / "skills" / "x"))
        self.git("add", "-A")
        p = self.staged()
        self.assertEqual(p.returncode, 1)
        self.assertIn("skills/x: path: private", p.stdout)

    def test_symlink_outside_the_repository_is_refused(self):
        os.symlink("../../elsewhere/file", str(self.repo / "link"))
        self.git("add", "-A")
        p = self.staged()
        self.assertEqual(p.returncode, 1)
        self.assertIn("link: path: private", p.stdout)

    def test_symlink_inside_the_repository_passes(self):
        self.write("notes/template.md", "t\n")
        os.symlink("template.md", str(self.repo / "notes" / "alias.md"))
        self.git("add", "-A")
        p = self.staged()
        self.assertEqual(p.returncode, 0, p.stdout)

    def test_binary_file_is_named_and_not_counted(self):
        (self.repo / "logo.png").write_bytes(b"\x89PNG\x00\x00acmecorp")
        self.git("add", "-A")
        p = self.staged()
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("logo.png: binary", p.stdout)
        self.assertNoValue(p)


class StagedAttributesTest(RepoCase):
    """githooks/README.md §Matching rules: git decides what is binary by .gitattributes too; leakscan decides
    by a NUL byte in the blob, so a text file marked `-diff` or `binary` is still read line by line."""

    def stage_attributes(self, text="*.svg -diff\n*.lock binary\n"):
        self.write(".gitattributes", text)

    def test_text_file_marked_not_diffable_is_scanned(self):
        self.stage_attributes()
        self.write("a.svg", "<svg><!-- acmecorp --></svg>\n")
        self.write("b.lock", "pinned = acmecorp\n")
        self.git("add", "-A")
        p = self.staged()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("a.svg:1: employer → work-acme", p.stdout)
        self.assertIn("b.lock:1: employer → work-acme", p.stdout)
        self.assertNotIn("binary", p.stdout)
        self.assertNoValue(p)

    def test_real_key_value_in_a_text_file_marked_binary_is_scanned(self):
        secrets = self.tmp / "fake.env"
        secrets.write_text(f"PROBE_VALUE={SECRET}\n", encoding="utf-8")
        self.stage_attributes()
        self.write("a.lock", f"token = {SECRET}\n")
        self.git("add", "-A")
        p = self.staged("--secrets", str(secrets))
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("a.lock:1: secret → PROBE_VALUE", p.stdout)
        self.assertNoValue(p)

    def test_modified_text_file_marked_not_diffable_is_scanned(self):
        self.stage_attributes()
        self.write("a.svg", "<svg/>\n")
        self.commit("svg")
        self.write("a.svg", "<svg/>\n<!-- acmecorp -->\n")
        self.git("add", "-A")
        p = self.staged()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("a.svg:2: employer → work-acme", p.stdout)

    def test_file_with_a_nul_byte_stays_binary_whatever_the_attributes(self):
        self.stage_attributes()
        (self.repo / "logo.svg").write_bytes(b"\x89PNG\x00\x00acmecorp")
        (self.repo / "logo.png").write_bytes(b"\x89PNG\x00\x00acmecorp")
        self.git("add", "-A")
        p = self.staged()
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("logo.svg: binary", p.stdout)
        self.assertIn("logo.png: binary", p.stdout)
        self.assertNoValue(p)

    def test_nul_byte_past_the_probe_is_not_binary(self):
        # git's own heuristic looks at the first 8000 bytes only, and so does `tree`.
        (self.repo / "late.dat").write_bytes(b"acmecorp\n" + b"x" * 9000 + b"\x00")
        self.git("add", "-A")
        p = self.staged()
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("late.dat:1: employer → work-acme", p.stdout)
        self.assertNotIn("binary", p.stdout)


SHIM = """#!/usr/bin/env python3
# Stands in for `git`: logs every call, makes one blob look 64 MB large, hands the rest to the real git.
import json, os, sys
args = sys.argv[1:]
with open(os.environ["SHIM_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(args) + "\\n")
if args[:2] == ["cat-file", "blob"] and args[2:3] == [os.environ.get("SHIM_FAKE_BLOB")]:
    chunk, written = b"\\0" * 65536, 0
    try:
        while written < 64 * 1024 * 1024:
            sys.stdout.buffer.write(chunk)
            sys.stdout.buffer.flush()
            written += len(chunk)
            with open(os.environ["SHIM_PROGRESS"], "a", encoding="utf-8") as progress:
                progress.write(f"{written}\\n")
    except BrokenPipeError:
        pass
    sys.exit(0)
os.execv(os.environ["SHIM_REAL_GIT"], [os.environ["SHIM_REAL_GIT"]] + args)
"""


class StagedBinaryProbeTest(RepoCase):
    """githooks/README.md §Matching rules: a binary file is probed from the head of its blob and left out of the
    text patch, so a large one is never loaded. `git` is a shim here that records what leakscan asks it."""

    def setUp(self):
        super().setUp()
        bin_dir = self.tmp / "shim"
        bin_dir.mkdir()
        shim = bin_dir / "git"
        shim.write_text(SHIM, encoding="utf-8")
        os.chmod(str(shim), 0o755)
        self.log = self.tmp / "git-calls.jsonl"
        self.progress = self.tmp / "blob-progress"
        self.shim_env = clean_env(PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}", SHIM_LOG=str(self.log),
                                  SHIM_PROGRESS=str(self.progress), SHIM_REAL_GIT=shutil.which("git"))

    def calls(self):
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def text_patches(self):
        return [c for c in self.calls() if "diff" in c and "--text" in c]

    def test_large_blob_is_probed_from_its_head_only(self):
        (self.repo / "big.bin").write_bytes(b"\0" * 16)
        self.write("notes.md", "call acmecorp\n")
        self.git("add", "-A")
        env = dict(self.shim_env, SHIM_FAKE_BLOB=self.git("rev-parse", ":big.bin"))
        p = self.staged(env=env)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("big.bin: binary", p.stdout)
        self.assertIn("notes.md:1: employer → work-acme", p.stdout)
        # what the fake blob got to write before leakscan stopped reading it: a whole read is 64 MB
        written = self.progress.read_text(encoding="utf-8").split() if self.progress.exists() else []
        self.assertLess(max(map(int, written), default=0), 4 * 1024 * 1024)

    def test_binary_file_never_reaches_the_text_patch(self):
        (self.repo / "big.bin").write_bytes(b"\x89PNG\x00\x00acmecorp")
        self.write("notes.md", "call acmecorp\n")
        self.git("add", "-A")
        p = self.staged(env=self.shim_env)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("big.bin: binary", p.stdout)
        patches = self.text_patches()
        self.assertEqual(len(patches), 1, patches)
        self.assertEqual(patches[0][patches[0].index("--") + 1:], ["notes.md"])

    def test_commit_of_binary_files_only_asks_for_no_text_patch(self):
        (self.repo / "a.bin").write_bytes(b"\x00acmecorp")
        (self.repo / "b.bin").write_bytes(b"\x00\x00")
        self.git("add", "-A")
        p = self.staged(env=self.shim_env)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("a.bin: binary", p.stdout)
        self.assertEqual(self.text_patches(), [])

    # A literal path, not a glob: `a*b.txt` must not pull the binary `aXb.txt` back into the patch.
    def test_pathspec_magic_in_a_name_is_read_literally(self):
        self.write("a*b.txt", "call acmecorp\n")
        self.write("[ab].txt", "call acmecorp\n")
        (self.repo / "aXb.txt").write_bytes(b"\x00acmecorp")
        (self.repo / "a.txt").write_bytes(b"\x00acmecorp")
        self.git("add", "-A")
        p = self.staged(env=self.shim_env)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("a*b.txt:1: employer → work-acme", p.stdout)
        self.assertIn("[ab].txt:1: employer → work-acme", p.stdout)
        self.assertSummary(p, 2, 2)
        self.assertIn("aXb.txt: binary", p.stdout)

    def test_pure_rename_is_not_read_again(self):
        self.write("old.txt", "call acmecorp\n")
        self.commit("old")
        self.git("mv", "old.txt", "new.txt")
        p = self.staged(env=self.shim_env)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        patch = self.text_patches()[0]
        self.assertEqual(sorted(patch[patch.index("--") + 1:]), ["new.txt", "old.txt"])

    def test_many_paths_are_diffed_in_several_calls(self):
        names = [f"{i:03d}-" + "d" * 90 + "/" + "f" * 100 + ".md" for i in range(400)]
        for name in names:
            self.write(name, "clean\n")
        self.write(names[0], "call acmecorp\n")
        self.write(names[-1], "call acmecorp\n")
        self.git("add", "-A")
        p = self.staged(env=self.shim_env)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn(f"{names[0]}:1: employer → work-acme", p.stdout)
        self.assertIn(f"{names[-1]}:1: employer → work-acme", p.stdout)
        patches = self.text_patches()
        self.assertGreater(len(patches), 1)
        self.assertEqual(sum(len(c) - c.index("--") - 1 for c in patches), len(names))

    def test_chunks_keep_the_paths_of_one_entry_together(self):
        spec = importlib.util.spec_from_file_location("leakscan_chunks", str(SCRIPT))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        groups = [["a"], ["bb", "cc"], ["dd", "ee"], ["f"]]
        self.assertEqual(module.chunk_paths(groups, 6), [["a", "bb", "cc"], ["dd", "ee", "f"]])
        self.assertEqual(module.chunk_paths(groups, 1), [["a"], ["bb", "cc"], ["dd", "ee"], ["f"]])
        self.assertEqual(module.chunk_paths([], 6), [])


# The shorter entry sits first: replacing it one by one would break the match of the longer one and leave
# "-billing" in the output.
NESTED = (
    "(?<![A-Za-z0-9])acmecorp(?![A-Za-z0-9])\tacct-a\temployer\n"
    "(?<![A-Za-z0-9])acmecorp-billing(?![A-Za-z0-9])\tacct-b\temployer\n"
)


class NestedEntriesTest(RepoCase):
    """githooks/README.md §Output: every denylist match in a printed name is replaced by its alias, an entry
    that sits inside a longer one included."""

    def setUp(self):
        super().setUp()
        self.denylist.write_text(NESTED, encoding="utf-8")

    def assertMasked(self, p):
        self.assertNoValue(p, "acmecorp", "billing")

    def test_staged_path_is_masked_as_one_interval(self):
        self.write("acmecorp-billing.md", "clean\n")
        self.git("add", "-A")
        p = self.staged()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("<acct-b>.md: path: employer → acct-b", p.stdout)
        self.assertMasked(p)

    def test_tree_path_is_masked_as_one_interval(self):
        self.write("notes/acmecorp-billing-prod.md", "clean\n")
        self.commit("notes")
        p = self.scan("tree", ".", "--denylist", str(self.denylist))
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("notes/<acct-b>-prod.md: path: employer → acct-b", p.stdout)
        self.assertMasked(p)

    def test_overlapping_entries_that_only_cross_are_merged(self):
        self.denylist.write_text("alpha-beta\tab\temployer\nbeta-gamma\tbg\temployer\n", encoding="utf-8")
        self.write("alpha-beta-gamma.md", "clean\n")
        self.git("add", "-A")
        p = self.staged()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("<ab>.md: path: employer → ab", p.stdout)
        self.assertNoValue(p, "alpha", "beta", "gamma")

    def test_key_name_is_masked_as_one_interval(self):
        secrets = self.tmp / "acmecorp-billing.json"
        secrets.write_text(f'{{"api_key": "{SECRET}"}}\n', encoding="utf-8")
        self.write("v.txt", f"{SECRET}\n")
        self.git("add", "-A")
        p = self.staged("--secrets", str(secrets))
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("v.txt:1: secret → <acct-b>.json:api_key", p.stdout)
        self.assertMasked(p)
        self.assertNoValue(p)


class DenylistSourceTest(RepoCase):
    def test_no_denylist_exits_zero_with_one_skip_line(self):
        self.write("notes.md", "acmecorp\n")
        self.git("add", "-A")
        p = self.scan("staged")
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertEqual(p.stderr.strip(), "leakscan: no denylist, skipped")

    def test_denylist_from_environment(self):
        self.write("notes.md", "acmecorp\n")
        self.git("add", "-A")
        p = self.scan("staged", env=clean_env(LEAKSCAN_DENYLIST=str(self.denylist)))
        self.assertEqual(p.returncode, 1)
        self.assertIn("notes.md:1: employer → work-acme", p.stdout)

    def test_default_denylist_is_private_under_the_toplevel(self):
        (self.repo / "private").mkdir()
        shutil.copy(str(self.denylist), str(self.repo / "private" / "denylist.tsv"))
        self.write("sub/notes.md", "acmecorp\n")
        self.git("add", "sub/notes.md")
        p = self.scan("staged", cwd=self.repo / "sub")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("sub/notes.md:1: employer → work-acme", p.stdout)

    def test_broken_line_exits_two_and_keeps_other_matches(self):
        self.denylist.write_text(DENYLIST + "acme(unclosed\tbroken\temployer\n", encoding="utf-8")
        self.write("notes.md", "acmecorp\n")
        self.git("add", "-A")
        p = self.staged()
        self.assertEqual(p.returncode, 2)
        self.assertIn("denylist line 6", p.stderr)
        self.assertIn("notes.md:1: employer → work-acme", p.stdout)
        self.assertNotIn("unclosed", p.stdout + p.stderr)

    def test_line_without_three_fields_exits_two(self):
        self.denylist.write_text("acmecorp\twork-acme\n", encoding="utf-8")
        self.write("notes.md", "clean\n")
        self.git("add", "-A")
        p = self.staged()
        self.assertEqual(p.returncode, 2)
        self.assertIn("denylist line 1", p.stderr)
        self.assertNoValue(p)

    def test_unknown_class_exits_two(self):
        self.denylist.write_text("acmecorp\twork-acme\tcustomer\n", encoding="utf-8")
        self.write("notes.md", "clean\n")
        self.git("add", "-A")
        p = self.staged()
        self.assertEqual(p.returncode, 2)
        self.assertIn("denylist line 1", p.stderr)

    def test_entry_matching_the_empty_string_exits_two(self):
        self.denylist.write_text("(?:acmecorp)?\twork-acme\temployer\n", encoding="utf-8")
        self.write("notes.md", "clean\n")
        self.git("add", "-A")
        p = self.staged()
        self.assertEqual(p.returncode, 2)
        self.assertIn("denylist line 1", p.stderr)

    # `tree` and `history` are the checks before publication: a pass without the list reads as a clean pass.
    def test_tree_and_history_without_a_denylist_exit_two_naming_the_sources(self):
        for mode in ("tree", "history"):
            with self.subTest(mode=mode):
                p = self.scan(mode, ".")
                self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
                self.assertIn("--denylist", p.stderr)
                self.assertIn("LEAKSCAN_DENYLIST", p.stderr)
                self.assertNotIn("matches in", p.stdout)

    def test_tree_and_history_of_a_clone_run_from_a_directory_without_private_exit_two(self):
        other = self.tmp / "clone"
        self.git("clone", "-q", str(self.repo), str(other), cwd=self.tmp)
        for mode in ("tree", "history"):
            with self.subTest(mode=mode):
                p = self.scan(mode, str(other), cwd=self.tmp)
                self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
                self.assertIn("LEAKSCAN_DENYLIST", p.stderr)
                self.assertNotIn("matches in", p.stdout)

    def test_tree_and_history_with_a_denylist_that_is_not_there_exit_two(self):
        absent = str(self.tmp / "absent.tsv")
        for mode in ("tree", "history"):
            with self.subTest(mode=mode, source="flag"):
                p = self.scan(mode, ".", "--denylist", absent)
                self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
            with self.subTest(mode=mode, source="environment"):
                p = self.scan(mode, ".", env=clean_env(LEAKSCAN_DENYLIST=absent))
                self.assertEqual(p.returncode, 2, p.stdout + p.stderr)

    def test_tree_takes_the_denylist_from_the_environment(self):
        p = self.scan("tree", ".", env=clean_env(LEAKSCAN_DENYLIST=str(self.denylist)))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertSummary(p, 0, 0)

    def test_tree_finds_the_default_denylist_under_the_toplevel(self):
        (self.repo / "private").mkdir()
        shutil.copy(str(self.denylist), str(self.repo / "private" / "denylist.tsv"))
        self.write("notes.md", "acmecorp\n")
        self.commit("notes")
        p = self.scan("tree", ".")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("notes.md:1: employer → work-acme", p.stdout)


class LinkedWorktreeTest(RepoCase):
    """`private/` and `.env` are untracked, so a linked worktree has neither: they stay at the main work tree
    (githooks/README.md §Limits). The hooks run there with the worktree's own root as the current directory."""

    def setUp(self):
        super().setUp()
        (self.repo / ".git" / "info" / "exclude").write_text("private/\n.env\n", encoding="utf-8")
        (self.repo / "private").mkdir()
        shutil.copy(str(self.denylist), str(self.repo / "private" / "denylist.tsv"))
        (self.repo / ".env").write_text(f"PROBE_VALUE={SECRET}\n", encoding="utf-8")
        self.linked = self.tmp / "linked"
        self.git("worktree", "add", "-q", str(self.linked), "-b", "feature")

    def stage(self, rel, text):
        path = self.linked / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        self.git("add", rel, cwd=self.linked)

    def test_staged_line_is_checked_against_the_denylist_of_the_main_work_tree(self):
        self.stage("x.txt", "call acmecorp\n")
        p = self.scan("staged", cwd=self.linked)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("x.txt:1: employer → work-acme", p.stdout)
        self.assertNoValue(p)

    def test_staged_line_is_checked_against_the_key_values_of_the_main_work_tree(self):
        self.stage("x.txt", f"{SECRET}\n")
        p = self.scan("staged", cwd=self.linked)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("x.txt:1: secret → PROBE_VALUE", p.stdout)
        self.assertNoValue(p)

    def test_subdirectory_of_a_linked_work_tree_finds_the_same_list(self):
        self.stage("sub/x.txt", "call acmecorp\n")
        p = self.scan("staged", cwd=self.linked / "sub")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("sub/x.txt:1: employer → work-acme", p.stdout)

    def test_clean_staged_file_passes_without_a_skip_line(self):
        self.stage("x.txt", "clean\n")
        p = self.scan("staged", cwd=self.linked)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(p.stderr, "")

    def test_message_is_checked_against_the_main_work_tree(self):
        msg = self.tmp / "MSG"
        msg.write_text(f"asked acmecorp\n{SECRET}\n", encoding="utf-8")
        p = self.scan("message", str(msg), cwd=self.linked)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn(":1: employer → work-acme", p.stdout)
        self.assertIn(":2: secret → PROBE_VALUE", p.stdout)
        self.assertNoValue(p)

    def test_tree_run_from_a_linked_work_tree_uses_the_main_denylist(self):
        (self.linked / "c.md").write_text("acmecorp\n", encoding="utf-8")
        self.git("add", "c.md", cwd=self.linked)
        self.git("commit", "-q", "--no-verify", "-m", "c", cwd=self.linked)
        p = self.scan("tree", ".", cwd=self.linked)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("c.md:1: employer → work-acme", p.stdout)

    def test_main_work_tree_without_a_denylist_refuses_in_a_linked_one_and_skips_in_the_main_one(self):
        (self.repo / "private" / "denylist.tsv").unlink()
        self.stage("x.txt", "clean\n")
        msg = self.tmp / "MSG"
        msg.write_text("clean\n", encoding="utf-8")
        for args in (("staged",), ("message", str(msg))):
            with self.subTest(mode=args[0]):
                p = self.scan(*args, cwd=self.linked)
                self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
                self.assertIn("linked worktree", p.stderr)
                self.assertIn("LEAKSCAN_DENYLIST", p.stderr)
                self.assertNotIn("skipped", p.stderr)
        self.write("y.txt", "clean\n")
        self.git("add", "y.txt")
        p = self.scan("staged")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(p.stderr.strip(), "leakscan: no denylist, skipped")

    def test_explicit_denylist_applies_in_a_linked_work_tree_without_one_at_the_main_tree(self):
        (self.repo / "private" / "denylist.tsv").unlink()
        self.stage("x.txt", "call acmecorp\n")
        p = self.scan("staged", "--denylist", str(self.denylist), cwd=self.linked)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("x.txt:1: employer → work-acme", p.stdout)
        p = self.scan("staged", cwd=self.linked, env=clean_env(LEAKSCAN_DENYLIST=str(self.denylist)))
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)

    def test_main_work_tree_that_cannot_be_found_refuses_unless_both_lists_are_given(self):
        main = self.tmp / "sep"
        self.git("init", "-q", "-b", "main", "--separate-git-dir", str(self.tmp / "sep.git"), str(main), cwd=self.tmp)
        (main / "a.txt").write_text("base\n", encoding="utf-8")
        self.git("add", "a.txt", cwd=main)
        self.git("commit", "-q", "--no-verify", "-m", "base", cwd=main)
        elsewhere = self.tmp / "sep-linked"
        self.git("worktree", "add", "-q", str(elsewhere), "-b", "f", cwd=main)
        (elsewhere / "x.txt").write_text("call acmecorp\n", encoding="utf-8")
        self.git("add", "x.txt", cwd=elsewhere)
        p = self.scan("staged", cwd=elsewhere)
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("main work tree", p.stderr)
        p = self.scan("staged", "--denylist", str(self.denylist), cwd=elsewhere)
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        secrets = self.tmp / "fake.env"
        secrets.write_text(f"PROBE_VALUE={SECRET}\n", encoding="utf-8")
        p = self.scan("staged", "--denylist", str(self.denylist), "--secrets", str(secrets), cwd=elsewhere)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("x.txt:1: employer → work-acme", p.stdout)


class SecretsTest(RepoCase):
    def secrets_file(self, text, name="fake.env"):
        path = self.tmp / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_secret_value_names_the_key_not_the_value(self):
        secrets = self.secrets_file(f"PROBE_VALUE={SECRET}\n")
        self.write("v.txt", f"x {SECRET} y\n")
        self.git("add", "-A")
        p = self.staged("--secrets", str(secrets))
        self.assertEqual(p.returncode, 1)
        self.assertIn("v.txt:1: secret → PROBE_VALUE", p.stdout)
        self.assertNoValue(p)

    def test_value_shorter_than_twelve_is_not_checked(self):
        secrets = self.secrets_file(f"PROBE_SHORT={SHORT}\n")
        self.write("v.txt", f"{SHORT}\n")
        self.git("add", "-A")
        p = self.staged("--secrets", str(secrets))
        self.assertEqual(p.returncode, 0, p.stdout)

    def test_secrets_from_environment_and_checked_without_denylist(self):
        other = self.secrets_file("PROBE_OTHER=syntheticother0042\n", name="other.env")
        secrets = self.secrets_file(f'PROBE_VALUE="{SECRET}"\n')
        self.write("v.txt", f"{SECRET}\nsyntheticother0042\n")
        self.git("add", "-A")
        p = self.scan("staged", env=clean_env(LEAKSCAN_SECRETS=f"{other}:{secrets}"))
        self.assertEqual(p.returncode, 1)
        self.assertIn("v.txt:1: secret → PROBE_VALUE", p.stdout)
        self.assertIn("v.txt:2: secret → PROBE_OTHER", p.stdout)
        self.assertIn("leakscan: no denylist, skipped", p.stderr)
        self.assertNoValue(p)

    def test_missing_explicit_secrets_file_exits_two(self):
        self.write("v.txt", "clean\n")
        self.git("add", "-A")
        p = self.staged("--secrets", str(self.tmp / "absent.env"))
        self.assertEqual(p.returncode, 2)
        self.assertIn("leakscan: cannot read", p.stderr)

    def test_default_secrets_are_env_and_owner_only_dotfiles_at_the_toplevel(self):
        env_file = self.repo / ".env"
        env_file.write_text(f"PROBE_VALUE={SECRET}\n", encoding="utf-8")
        key_file = self.repo / ".probe-client.json"
        key_file.write_text('{"installed": {"client_secret": "syntheticclient0042", '
                            '"token_uri": "https://oauth.example.org/token", "type": "authorized_probe"}}',
                            encoding="utf-8")
        os.chmod(str(key_file), 0o600)
        shared = self.repo / ".shared-note"
        shared.write_text("syntheticshared0042\n", encoding="utf-8")
        os.chmod(str(shared), 0o644)
        self.write("v.txt", f"{SECRET}\nsyntheticclient0042\nhttps://oauth.example.org/token\n"
                            "authorized_probe\nsyntheticshared0042\n")
        self.git("add", "v.txt")
        p = self.staged()
        self.assertEqual(p.returncode, 1)
        self.assertIn("v.txt:1: secret → PROBE_VALUE", p.stdout)
        self.assertIn("v.txt:2: secret → .probe-client.json:installed.client_secret", p.stdout)
        self.assertSummary(p, 2, 1)
        self.assertNoValue(p, SECRET, "syntheticclient0042")

    def test_raw_token_file_names_the_file(self):
        secrets = self.secrets_file(f"{SECRET}\n", name=".probe-token")
        self.write("v.txt", f"token: {SECRET}\n")
        self.git("add", "-A")
        p = self.staged("--secrets", str(secrets))
        self.assertEqual(p.returncode, 1)
        self.assertIn("v.txt:1: secret → .probe-token", p.stdout)
        self.assertNoValue(p)

    # The alias of a secret is a name from the data; one that carries a denylist entry is printed masked.
    def test_key_file_name_with_a_denylist_entry_is_masked(self):
        secrets = self.secrets_file(f"{SECRET}\n", name=f".{NAME}-token")
        self.write("v.txt", f"token: {SECRET}\n")
        self.git("add", "-A")
        p = self.staged("--secrets", str(secrets))
        self.assertEqual(p.returncode, 1)
        self.assertIn("v.txt:1: secret → .<work-acme>-token", p.stdout)
        self.assertNoValue(p)

    def test_env_key_name_with_a_denylist_entry_is_masked(self):
        secrets = self.secrets_file(f"{NAME}_api_token={SECRET}\n")
        self.write("v.txt", f"{SECRET}\n")
        self.git("add", "-A")
        p = self.staged("--secrets", str(secrets))
        self.assertEqual(p.returncode, 1)
        self.assertIn("v.txt:1: secret → <work-acme>_api_token", p.stdout)
        self.assertNoValue(p)

    def test_json_field_path_with_a_denylist_entry_is_masked(self):
        secrets = self.secrets_file(f'{{"{NAME}_app": {{"client_secret": "{SECRET}"}}}}', name="fake.json")
        self.write("v.txt", f"{SECRET}\n")
        self.git("add", "-A")
        p = self.staged("--secrets", str(secrets))
        self.assertEqual(p.returncode, 1)
        self.assertIn("v.txt:1: secret → fake.json:<work-acme>_app.client_secret", p.stdout)
        self.assertNoValue(p)

    def test_denylist_alias_is_printed_as_the_author_wrote_it(self):
        self.write("v.txt", f"call {NAME}\n")
        self.git("add", "-A")
        p = self.staged()
        self.assertIn("v.txt:1: employer → work-acme", p.stdout)

    # One line that is not KEY=VALUE used to turn the whole file into raw tokens, and the bare values stopped matching.
    def test_stray_line_leaves_the_other_keys_checked(self):
        secrets = self.secrets_file(f"A_KEY={SECRET}\nstray line here\n")
        self.write("v.txt", f"x {SECRET} y\n")
        self.git("add", "-A")
        p = self.staged("--secrets", str(secrets))
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("v.txt:1: secret → A_KEY", p.stdout)
        self.assertNoValue(p)

    # `lib/claude_env.py` reads any line with `=` as a pair, so a key name that is not an identifier still holds a value.
    def test_key_name_that_is_not_an_identifier_still_holds_a_value(self):
        secrets = self.secrets_file(f"my-key={SECRET}\nexport OTHER.KEY = {SECRET}2\n")
        self.write("v.txt", f"x {SECRET} y\nz {SECRET}2 w\n")
        self.git("add", "-A")
        p = self.staged("--secrets", str(secrets))
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("v.txt:1: secret → my-key", p.stdout)
        self.assertIn("v.txt:2: secret → OTHER.KEY", p.stdout)
        self.assertNoValue(p)

    # A base64 token ends in `=`: that is padding, not an assignment, and the whole line stays a raw token.
    def test_raw_token_with_base64_padding_is_not_taken_for_a_pair(self):
        token = "syn+thetic/token0042probe=="
        secrets = self.secrets_file(f"{token}\n", name=".probe-token")
        self.write("v.txt", f"token: {token}\n")
        self.git("add", "-A")
        p = self.staged("--secrets", str(secrets))
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("v.txt:1: secret → .probe-token", p.stdout)
        self.assertNoValue(p, token)

    def test_stray_line_is_a_raw_token_of_its_own(self):
        secrets = self.secrets_file(f"A_KEY={SECRET}\nstrayvalue0042probe\n", name="fake.env")
        self.write("v.txt", "strayvalue0042probe\n")
        self.git("add", "-A")
        p = self.staged("--secrets", str(secrets))
        self.assertEqual(p.returncode, 1)
        self.assertIn("v.txt:1: secret → fake.env", p.stdout)
        self.assertNoValue(p, "strayvalue0042probe")

    def test_url_under_a_secret_key_is_checked(self):
        hook = "https://hooks.example.org/services/syntheticpath0042"
        secrets = self.secrets_file(f"WEBHOOK_SECRET={hook}\n")
        self.write("v.txt", f"post to {hook}\n")
        self.git("add", "-A")
        p = self.staged("--secrets", str(secrets))
        self.assertEqual(p.returncode, 1)
        self.assertIn("v.txt:1: secret → WEBHOOK_SECRET", p.stdout)
        self.assertNoValue(p, "syntheticpath0042")

    def test_key_name_holding_uri_inside_a_word_is_not_an_address(self):
        hook = "https://hooks.example.org/services/syntheticpath0042"
        secrets = self.secrets_file(f"SECURITY_TOKEN={hook}\n")
        self.write("v.txt", f"post to {hook}\n")
        self.git("add", "-A")
        p = self.staged("--secrets", str(secrets))
        self.assertEqual(p.returncode, 1)
        self.assertIn("v.txt:1: secret → SECURITY_TOKEN", p.stdout)

    def test_url_under_an_address_key_is_public_text(self):
        secrets = self.secrets_file("WIKI_URL=https://wiki.example.org\nPROBE_VALUE=" + SECRET + "\n")
        self.write("v.txt", "see https://wiki.example.org for it\n")
        self.git("add", "-A")
        p = self.staged("--secrets", str(secrets))
        self.assertEqual(p.returncode, 0, p.stdout)


class StagedSpeedTest(RepoCase):
    def test_fifty_files_within_five_seconds(self):
        entries = "".join(f"(?<![A-Za-z0-9])probe{i:03d}(?![A-Za-z0-9])\talias-{i}\temployer\n" for i in range(60))
        self.denylist.write_text(DENYLIST + entries, encoding="utf-8")
        body = "".join(f"ordinary line {j} of text with no names in it\n" for j in range(400))
        for i in range(50):
            self.write(f"dir{i % 5}/file{i}.md", body)
        self.git("add", "-A")
        started = time.monotonic()
        p = self.staged()
        elapsed = time.monotonic() - started
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertLess(elapsed, 5.0)


class MessageTest(RepoCase):
    def message(self, text):
        path = self.tmp / "COMMIT_EDITMSG"
        path.write_text(text, encoding="utf-8")
        return path

    def test_message_line_reports_class_and_alias(self):
        msg = self.message("fix(x): clean subject\n\nasked acmecorp for it\n")
        p = self.scan("message", str(msg), "--denylist", str(self.denylist))
        self.assertEqual(p.returncode, 1)
        self.assertIn("COMMIT_EDITMSG:3: employer → work-acme", p.stdout)
        self.assertNoValue(p)

    def test_scissors_tail_is_skipped_and_comment_lines_above_it_are_checked(self):
        msg = self.message("subject\n# acmecorp in a comment\n"
                           "# ------------------------ >8 ------------------------\n"
                           "diff --git a/x b/x\n+acmecorp\n")
        p = self.scan("message", str(msg), "--denylist", str(self.denylist))
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("COMMIT_EDITMSG:2: employer → work-acme", p.stdout)
        self.assertSummary(p, 1, 1)
        self.assertNoValue(p)

    def test_secret_on_a_comment_line(self):
        secrets = self.tmp / "fake.env"
        secrets.write_text(f"PROBE_VALUE={SECRET}\n", encoding="utf-8")
        msg = self.message(f"subject\n\n# {SECRET}\n")
        p = self.scan("message", str(msg), "--denylist", str(self.denylist), "--secrets", str(secrets))
        self.assertEqual(p.returncode, 1)
        self.assertIn("COMMIT_EDITMSG:3: secret → PROBE_VALUE", p.stdout)
        self.assertNoValue(p)

    # `commit -m` keeps a scissors line the author typed; only git's own `commit -v` tail is skipped.
    def test_scissors_line_written_by_hand_hides_nothing_below_it(self):
        msg = self.message("subject\n# ------------------------ >8 ------------------------\nasked acmecorp\n")
        p = self.scan("message", str(msg), "--denylist", str(self.denylist))
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("COMMIT_EDITMSG:3: employer → work-acme", p.stdout)
        self.assertNoValue(p)

    def test_scissors_tail_of_git_is_comment_lines_then_the_diff(self):
        msg = self.message("subject\n# ------------------------ >8 ------------------------\n"
                           "# Do not modify or remove the line above.\n# Everything below it will be ignored.\n"
                           "diff --git a/x b/x\n+acmecorp\n")
        p = self.scan("message", str(msg), "--denylist", str(self.denylist))
        self.assertEqual(p.returncode, 0, p.stdout)

    def test_scissors_line_followed_by_comments_only_hides_nothing(self):
        msg = self.message("subject\n# ------------------------ >8 ------------------------\n# note\n\nasked acmecorp\n")
        p = self.scan("message", str(msg), "--denylist", str(self.denylist))
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("COMMIT_EDITMSG:5: employer → work-acme", p.stdout)

    # git cuts the `commit -v` tail at "\n# --- >8 ---\n" only: after a CRLF-converting editor the scissors line
    # ends in "\r", nothing is cut, and the diff, removed lines included, is committed as message text.
    def test_scissors_line_ending_in_crlf_cuts_nothing(self):
        msg = self.message("subject\r\n# ------------------------ >8 ------------------------\r\n"
                           "# Do not modify or remove the line above.\r\n"
                           "diff --git a/x b/x\r\n-acmecorp\r\n")
        p = self.scan("message", str(msg), "--denylist", str(self.denylist))
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("COMMIT_EDITMSG:5: employer → work-acme", p.stdout)
        self.assertNoValue(p)

    def body(self, text):
        return self.scan("body", str(self.message(text)), "--denylist", str(self.denylist))

    def test_body_is_the_message_above_the_commit_verbose_tail(self):
        p = self.body("subject\n# a comment\n# ------------------------ >8 ------------------------\n"
                      "# Do not modify or remove the line above.\ndiff --git a/x b/x\n+acmecorp\n")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout, "subject\n# a comment\n")
        self.assertEqual(p.stderr, "")

    def test_body_of_a_message_without_a_tail_is_the_message(self):
        text = "subject\n\nbody line\n"
        self.assertEqual(self.body(text).stdout, text)
        hand = "subject\n# ------------------------ >8 ------------------------\nasked acmecorp\n"
        self.assertEqual(self.body(hand).stdout, hand)

    def test_body_keeps_what_git_keeps_when_the_scissors_line_ends_in_crlf(self):
        text = ("subject\r\n# ------------------------ >8 ------------------------\r\n"
                "diff --git a/x b/x\r\n-acmecorp\r\n")
        path = self.message(text)
        p = subprocess.run([sys.executable, str(SCRIPT), "body", str(path)], env=self.env, capture_output=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout, text.encode("utf-8"))

    def test_body_of_an_unreadable_file_exits_two(self):
        p = self.scan("body", str(self.tmp / "absent"))
        self.assertEqual(p.returncode, 2)
        self.assertEqual(p.stdout, "")
        self.assertIn("leakscan: cannot read", p.stderr)

    def test_secret_in_message(self):
        secrets = self.tmp / "fake.env"
        secrets.write_text(f"PROBE_VALUE={SECRET}\n", encoding="utf-8")
        msg = self.message(f"subject {SECRET}\n")
        p = self.scan("message", str(msg), "--denylist", str(self.denylist), "--secrets", str(secrets))
        self.assertEqual(p.returncode, 1)
        self.assertIn("COMMIT_EDITMSG:1: secret → PROBE_VALUE", p.stdout)
        self.assertNoValue(p)

    def test_unreadable_message_file_exits_two(self):
        p = self.scan("message", str(self.tmp / "absent"), "--denylist", str(self.denylist))
        self.assertEqual(p.returncode, 2)
        self.assertIn("leakscan: cannot read", p.stderr)


class TreeTest(RepoCase):
    def test_tracked_content_and_paths_are_counted(self):
        self.write("a.md", "acmecorp\nclean\nЗорину\n")
        self.write("acmecorp/b.md", "clean\n")
        self.commit("tree")
        p = self.scan("tree", ".", "--denylist", str(self.denylist))
        self.assertEqual(p.returncode, 1)
        self.assertIn("a.md:1: employer → work-acme", p.stdout)
        self.assertIn("a.md:3: personal → colleague", p.stdout)
        self.assertIn("<work-acme>/b.md: path: employer → work-acme", p.stdout)
        self.assertSummary(p, 3, 2)
        self.assertNoValue(p)

    def test_clean_tree_prints_zero(self):
        p = self.scan("tree", ".", "--denylist", str(self.denylist))
        self.assertEqual(p.returncode, 0)
        self.assertSummary(p, 0, 0)

    def test_untracked_file_is_not_read(self):
        self.write("untracked.md", "acmecorp\n")
        p = self.scan("tree", ".", "--denylist", str(self.denylist))
        self.assertEqual(p.returncode, 0, p.stdout)

    def test_tree_of_another_directory_uses_the_callers_denylist(self):
        other = self.tmp / "clone"
        self.git("clone", "-q", str(self.repo), str(other), cwd=self.tmp)
        (other / "c.md").write_text("acmecorp\n", encoding="utf-8")
        self.git("add", "-A", cwd=other)
        self.git("commit", "-qm", "c", cwd=other)
        p = self.scan("tree", str(other), "--denylist", str(self.denylist))
        self.assertEqual(p.returncode, 1)
        self.assertIn("c.md:1: employer → work-acme", p.stdout)

    def test_tracked_symlink_into_private_is_private_class(self):
        os.symlink("../private/rules/x.md", str(self.repo / "README.link"))
        self.commit("link")
        p = self.scan("tree", ".", "--denylist", str(self.denylist))
        self.assertEqual(p.returncode, 1)
        self.assertIn("README.link: path: private", p.stdout)

    def test_binary_file_is_named(self):
        (self.repo / "img.bin").write_bytes(b"\x00\x01acmecorp")
        self.commit("bin")
        p = self.scan("tree", ".", "--denylist", str(self.denylist))
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("img.bin: binary", p.stdout)
        self.assertNoValue(p)

    # gitleaks alone misses the shapes of the author's own keys, and `tree` is the check before publication.
    def test_real_key_value_in_a_tracked_file_is_counted(self):
        secrets = self.tmp / "fake.env"
        secrets.write_text(f"PROBE_VALUE={SECRET}\n", encoding="utf-8")
        self.write("v.txt", f"clean\nx {SECRET} y\n")
        self.commit("value")
        p = self.scan("tree", ".", "--denylist", str(self.denylist), "--secrets", str(secrets))
        self.assertEqual(p.returncode, 1)
        self.assertIn("v.txt:2: secret → PROBE_VALUE", p.stdout)
        self.assertSummary(p, 1, 1)
        self.assertNoValue(p)

    def test_real_key_value_comes_from_the_callers_toplevel(self):
        (self.repo / ".env").write_text(f"PROBE_VALUE={SECRET}\n", encoding="utf-8")
        other = self.tmp / "clone"
        self.git("clone", "-q", str(self.repo), str(other), cwd=self.tmp)
        (other / "c.md").write_text(f"{SECRET}\n", encoding="utf-8")
        self.git("add", "-A", cwd=other)
        self.git("commit", "-qm", "c", cwd=other)
        p = self.scan("tree", str(other), "--denylist", str(self.denylist))
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("c.md:1: secret → PROBE_VALUE", p.stdout)
        self.assertNoValue(p)

    def test_not_a_repository_exits_two(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        p = self.scan("tree", str(plain), "--denylist", str(self.denylist), cwd=self.tmp)
        self.assertEqual(p.returncode, 2)
        self.assertIn("not a git repository", p.stderr)

    # Python 3.9's Path.is_symlink() raises on EACCES where 3.15 answers False: the traceback carried the path
    # unmasked and the exit code was 1. The suite runs on both interpreters (githooks/README.md §Tests).
    @unittest.skipIf(os.geteuid() == 0, "root searches a directory whatever its mode")
    def test_file_under_a_directory_without_search_permission_is_an_error_not_a_traceback(self):
        self.write("notes/acmecorp-x.md", "clean\n")
        self.commit("notes")
        notes = self.repo / "notes"
        os.chmod(str(notes), 0)
        self.addCleanup(os.chmod, str(notes), 0o755)
        p = self.scan("tree", ".", "--denylist", str(self.denylist))
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        self.assertIn("leakscan: cannot read notes/<work-acme>-x.md", p.stderr)
        self.assertIn("notes/<work-acme>-x.md: path: employer → work-acme", p.stdout)
        self.assertNoValue(p)


class HistoryTest(RepoCase):
    def test_author_address_message_and_identities(self):
        env = clean_env(GIT_AUTHOR_EMAIL="dev@acmecorp.example")
        self.write("x.txt", "x\n")
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "subject\n\nfor Зорину", env=env)
        sha7 = self.git("rev-parse", "--short=7", "HEAD")
        p = self.scan("history", ".", "--denylist", str(self.denylist))
        self.assertEqual(p.returncode, 1)
        self.assertIn(f"commit {sha7}: author: employer → work-acme", p.stdout)
        self.assertIn(f"commit {sha7}: message:3: personal → colleague", p.stdout)
        self.assertNotIn(f"commit {sha7}: committer:", p.stdout)
        lines = p.stdout.strip().splitlines()
        self.assertEqual(lines[-2], "leakscan: identities 2")
        self.assertSummary(p, 2, 1)
        self.assertNoValue(p)

    def test_real_key_value_in_a_message_is_counted(self):
        secrets = self.tmp / "fake.env"
        secrets.write_text(f"PROBE_VALUE={SECRET}\n", encoding="utf-8")
        self.write("x.txt", "x\n")
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", f"subject\n\nhad {SECRET} in it")
        sha7 = self.git("rev-parse", "--short=7", "HEAD")
        p = self.scan("history", ".", "--denylist", str(self.denylist), "--secrets", str(secrets))
        self.assertEqual(p.returncode, 1)
        self.assertIn(f"commit {sha7}: message:3: secret → PROBE_VALUE", p.stdout)
        self.assertNoValue(p)

    def test_single_identity_clean_history(self):
        p = self.scan("history", ".", "--denylist", str(self.denylist))
        self.assertEqual(p.returncode, 0)
        self.assertIn("leakscan: identities 1", p.stdout)
        self.assertSummary(p, 0, 0)


class UnexpectedErrorTest(RepoCase):
    """An exception the scanner did not foresee must not print a traceback: its text can carry a path or a value."""

    def run_main(self, failing, exception):
        spec = importlib.util.spec_from_file_location("leakscan_under_test", str(SCRIPT))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        cwd = os.getcwd()
        os.chdir(str(self.repo))
        self.addCleanup(os.chdir, cwd)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(module, failing, side_effect=exception), \
                mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stderr", err):
            code = module.main(["tree", ".", "--denylist", str(self.denylist)])
        return code, out.getvalue(), err.getvalue()

    def test_exception_prints_its_type_and_never_its_text(self):
        code, out, err = self.run_main("scan_tree", RuntimeError(f"cannot open {NAME} {SECRET}"))
        self.assertEqual(code, 2, out + err)
        self.assertIn("leakscan: internal error: RuntimeError", err)
        self.assertNotIn("Traceback", err)
        for value in (NAME, SECRET):
            self.assertNotIn(value, out + err)


class PrepushTest(RepoCase):
    def setUp(self):
        super().setUp()
        self.remote = self.tmp / "remote.git"
        self.git("init", "-q", "--bare", str(self.remote), cwd=self.tmp)
        self.git("remote", "add", "origin", str(self.remote))
        self.git("push", "-q", "origin", "main")

    def prepush(self, line, remote="origin", **env):
        return self.scan("prepush", remote, stdin=line + "\n", env=clean_env(**env))

    def second_root(self):
        self.git("checkout", "-q", "--orphan", "x")
        self.git("commit", "-q", "--no-verify", "--allow-empty", "-m", "second root")
        sha = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "main")
        return sha

    def test_branch_from_a_second_root_is_refused(self):
        root = self.second_root()
        p = self.prepush(f"refs/heads/x {root} refs/heads/x {ZERO}")
        self.assertEqual(p.returncode, 1)
        self.assertIn(f"commit {root[:7]}: root → refs/heads/x", p.stdout)

    def test_commit_on_top_of_the_known_root_passes(self):
        base = self.git("rev-parse", "HEAD")
        self.write("n.txt", "n\n")
        head = self.commit("next")
        p = self.prepush(f"refs/heads/main {head} refs/heads/main {base}")
        self.assertEqual(p.returncode, 0, p.stdout)

    def test_new_branch_on_the_known_history_passes(self):
        self.write("n.txt", "n\n")
        head = self.commit("next")
        p = self.prepush(f"refs/heads/topic {head} refs/heads/topic {ZERO}")
        self.assertEqual(p.returncode, 0, p.stdout)

    def test_archive_remote_passes(self):
        root = self.second_root()
        p = self.prepush(f"refs/heads/x {root} refs/heads/x {ZERO}", remote="archive")
        self.assertEqual(p.returncode, 0, p.stdout)

    def test_allow_root_passes_only_its_own_sha(self):
        root = self.second_root()
        line = f"refs/heads/x {root} refs/heads/x {ZERO}"
        self.assertEqual(self.prepush(line, LEAKSCAN_ALLOW_ROOT=root).returncode, 0)
        other = self.git("rev-parse", "main")
        self.assertEqual(self.prepush(line, LEAKSCAN_ALLOW_ROOT=other).returncode, 1)

    # A value that names no commit (a typo, the sha of another clone) must stop the push with its own reason: the
    # refusal of the root alone would send the author looking for the fault in the hook.
    def test_allow_root_that_names_no_commit_exits_two_naming_the_variable(self):
        root = self.second_root()
        line = f"refs/heads/x {root} refs/heads/x {ZERO}"
        for value in ("not-a-commit", "0123456789abcdef0123456789abcdef01234567", f"{root}-typo"):
            with self.subTest(value=value):
                p = self.prepush(line, LEAKSCAN_ALLOW_ROOT=value)
                self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
                self.assertIn("leakscan: LEAKSCAN_ALLOW_ROOT does not name a commit", p.stderr)
                self.assertEqual(p.stdout, "")

    def test_empty_allow_root_is_not_set(self):
        root = self.second_root()
        p = self.prepush(f"refs/heads/x {root} refs/heads/x {ZERO}", LEAKSCAN_ALLOW_ROOT=" ")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn(f"commit {root[:7]}: root → refs/heads/x", p.stdout)

    def test_url_remote_without_tracking_refs_refuses_unknown_root(self):
        root = self.second_root()
        p = self.prepush(f"refs/heads/x {root} refs/heads/x {ZERO}", remote=str(self.remote))
        self.assertEqual(p.returncode, 1)

    def test_url_remote_excludes_what_the_remote_ref_already_has(self):
        base = self.git("rev-parse", "HEAD")
        self.write("n.txt", "n\n")
        head = self.commit("next")
        p = self.prepush(f"refs/heads/main {head} refs/heads/main {base}", remote=str(self.remote))
        self.assertEqual(p.returncode, 0, p.stdout)

    def test_ref_deletion_passes(self):
        p = self.prepush(f"(delete) {ZERO} refs/heads/old {self.git('rev-parse', 'HEAD')}")
        self.assertEqual(p.returncode, 0, p.stdout)

    # git hands the source of a push over as it was typed, so a revision expression keeps its spaces.
    def test_source_expression_with_spaces_is_parsed_from_the_right(self):
        root = self.second_root()
        p = self.prepush(f"x^{{/second root}} {root} refs/heads/z {ZERO}")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn(f"commit {root[:7]}: root → x^{{/second root}}", p.stdout)

    def test_line_that_does_not_parse_exits_two(self):
        root = self.second_root()
        for line in ("garbage", f"refs/heads/x {root} refs/heads/x", f"refs/heads/x nothex refs/heads/x {ZERO}"):
            with self.subTest(line=line):
                p = self.prepush(line)
                self.assertEqual(p.returncode, 2, p.stdout)
                self.assertIn("leakscan: pre-push input line 1 cannot be parsed", p.stderr)

    def test_lightweight_tag_on_a_second_root_is_refused(self):
        root = self.second_root()
        self.git("tag", "light", root)
        p = self.prepush(f"refs/tags/light {root} refs/tags/light {ZERO}")
        self.assertEqual(p.returncode, 1)
        self.assertIn(f"commit {root[:7]}: root → refs/tags/light", p.stdout)

    def test_annotated_tag_on_a_second_root_is_refused(self):
        root = self.second_root()
        self.git("tag", "-a", "-m", "annotated", "noted", root)
        tag = self.git("rev-parse", "noted")
        self.assertNotEqual(tag, root)
        p = self.prepush(f"refs/tags/noted {tag} refs/tags/noted {ZERO}")
        self.assertEqual(p.returncode, 1)
        self.assertIn(f"commit {root[:7]}: root → refs/tags/noted", p.stdout)

    def test_ref_name_with_a_denylist_entry_is_masked(self):
        root = self.second_root()
        for ref in (f"refs/heads/{NAME}-x", f"refs/tags/{NAME}-v1"):
            with self.subTest(ref=ref):
                p = self.prepush(f"{ref} {root} {ref} {ZERO}", LEAKSCAN_DENYLIST=str(self.denylist))
                self.assertEqual(p.returncode, 1)
                self.assertIn(f"commit {root[:7]}: root → {ref.replace(NAME, '<work-acme>')}", p.stdout)
                self.assertNoValue(p, NAME)

    def test_ref_name_with_nested_denylist_entries_is_masked_as_one_interval(self):
        root = self.second_root()
        nested = self.tmp / "nested.tsv"
        nested.write_text(NESTED, encoding="utf-8")
        ref = f"refs/heads/{NAME}-billing-x"
        p = self.prepush(f"{ref} {root} {ref} {ZERO}", LEAKSCAN_DENYLIST=str(nested))
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn(f"commit {root[:7]}: root → refs/heads/<acct-b>-x", p.stdout)
        self.assertNoValue(p, NAME, "billing")

    def test_url_credentials_of_a_refused_push_are_not_printed(self):
        root = self.second_root()
        line = f"refs/heads/x {root} refs/heads/x {ZERO}\n"
        typed = (
            ("https://u:syntheticTok0042probe@example.org/r.git", "https://example.org/r.git"),
            ("https://u:synthetic@Tok0042probe@example.org/r.git", "https://example.org/r.git"),
            ("https://syntheticTok0042probe@example.org/r.git", "https://example.org/r.git"),
            ("syntheticTok0042probe@example.org:r.git", "example.org:r.git"),
        )
        for remote, shown in typed:
            with self.subTest(remote=remote):
                # argument 2 is the URL git pushes to; the typed form (argument 1) is what the hook may print
                p = self.scan("prepush", remote, str(self.remote), stdin=line, env=clean_env())
                self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
                self.assertIn(f"would carry another history to {shown}", p.stdout)
                self.assertNoValue(p, "syntheticTok0042probe", "synthetic@Tok0042probe", "Tok0042probe")

    def test_remote_name_is_printed_as_it_is(self):
        root = self.second_root()
        p = self.prepush(f"refs/heads/x {root} refs/heads/x {ZERO}")
        self.assertIn("would carry another history to origin", p.stdout)

    # What the remote stores is what it vouches for. A remote-tracking ref in this clone is a memory of an
    # earlier address, and a root reachable only from it has not reached this remote.
    def test_stale_remote_tracking_ref_does_not_vouch_for_a_root(self):
        root = self.second_root()
        self.git("update-ref", "refs/remotes/origin/old", root)
        for ref in ("refs/tags/light", "refs/heads/x"):
            with self.subTest(ref=ref):
                p = self.prepush(f"{ref} {root} {ref} {ZERO}")
                self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
                self.assertIn(f"commit {root[:7]}: root → {ref}", p.stdout)

    def test_root_the_remote_stores_passes_before_publication(self):
        # Before publication `origin` is the private archive and already stores the old roots (ADR-064).
        root = self.second_root()
        self.git("push", "-q", "origin", "x")
        for ref in ("refs/heads/y", "refs/tags/v1"):
            with self.subTest(ref=ref):
                p = self.prepush(f"{ref} {root} {ref} {ZERO}")
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_tag_object_the_remote_stores_vouches_for_its_root(self):
        root = self.second_root()
        self.git("tag", "-a", "-m", "annotated", "noted", root)
        self.git("push", "-q", "origin", "noted")
        tag = self.git("rev-parse", "noted")
        p = self.prepush(f"refs/heads/y {root} refs/heads/y {ZERO}")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertNotEqual(tag, root)

    def test_remote_that_cannot_be_listed_stops_the_push(self):
        root = self.second_root()
        p = self.prepush(f"refs/heads/x {root} refs/heads/x {ZERO}", remote="nowhere")
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("cannot list the refs of the remote", p.stderr)

    def test_deletion_needs_no_listing_of_the_remote(self):
        p = self.prepush(f"(delete) {ZERO} refs/heads/old {self.git('rev-parse', 'HEAD')}", remote="nowhere")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
