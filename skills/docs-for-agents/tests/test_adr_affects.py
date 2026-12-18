"""Tests for adr_affects.py — run: python3 -m unittest discover -s ~/.claude/skills/docs-for-agents/tests -v"""
import importlib.util
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "adr_affects.py"
CORPUS = HERE / "fixtures" / "doctor-corpus"

spec = importlib.util.spec_from_file_location("adr_affects", SCRIPT)
aa = importlib.util.module_from_spec(spec)
spec.loader.exec_module(aa)

# /usr/bin/python3 on macOS is 3.9; the refusal path itself is tested on every version (ExitCodeTest).
needs_full_match = unittest.skipUnless(sys.version_info >= (3, 13), "glob matching needs PurePath.full_match, Python 3.13+")


def adr(title, *, header="", decision="Do the thing.", rest=""):
    return (f"# {title}\n\n{header}\n## Context\n\nWhy.\n\n## Decision\n\n{decision}\n\n"
            f"## Consequences\n\n- **Rejected: other.** Because.\n{rest}")


class Repo:
    """A throwaway repository with docs/adr/ and an optional git history."""

    def __init__(self, git=False):
        self.path = Path(tempfile.mkdtemp())
        (self.path / "docs/adr").mkdir(parents=True)
        self.git = git
        if git:
            self.run("init", "-q")
            self.run("config", "user.email", "t@t")
            self.run("config", "user.name", "t")

    def run(self, *args):
        return subprocess.run(["git", *args], cwd=self.path, capture_output=True, text=True, check=True).stdout

    def write(self, rel, text=""):
        p = self.path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def commit(self, message="c"):
        self.run("add", "-A")
        self.run("commit", "-q", "-m", message)

    def corpus(self):
        return aa.load_corpus(self.path)

    def close(self):
        shutil.rmtree(self.path)


class ParseTest(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()

    def tearDown(self):
        self.repo.close()

    def one(self, name, text):
        self.repo.write(f"docs/adr/{name}", text)
        (rec,) = [r for r in self.repo.corpus() if r.file.endswith(name)]
        return rec

    def test_corpus_takes_adr_files_only(self):
        self.repo.write("docs/adr/adr-007-x.md", adr("ADR-007: X"))
        self.repo.write("docs/adr/adr-template.md", adr("ADR-NNN: T"))
        self.repo.write("docs/adr/README.md", "# index")
        self.repo.write("docs/adr/notes.md", adr("ADR-009: not by name"))
        recs = self.repo.corpus()
        self.assertEqual([r.id for r in recs], ["ADR-007"])
        self.assertEqual(recs[0].number, 7)
        self.assertEqual(recs[0].file, "docs/adr/adr-007-x.md")

    def test_template_word_in_a_slug_is_still_an_adr(self):
        self.repo.write("docs/adr/adr-012-template-engine.md", adr("ADR-012: Template engine"))
        self.repo.write("docs/adr/adr-000-template.md", adr("ADR-NNN: T"))
        self.assertEqual([r.id for r in self.repo.corpus()], ["ADR-012"])

    def corpus_with_unreadable(self):
        self.repo.write("docs/adr/adr-001-a.md", adr("ADR-001: A", header="- **Affects:** src/**\n"))
        (self.repo.path / "docs/adr/adr-002-dir.md").mkdir()
        (self.repo.path / "docs/adr/adr-003-link.md").symlink_to(self.repo.path / "missing.md")
        return {r.id: r for r in self.repo.corpus()}

    def test_unreadable_adr_is_an_error_and_the_rest_is_read(self):
        recs = self.corpus_with_unreadable()
        self.assertEqual(sorted(recs), ["ADR-001", "ADR-002", "ADR-003"])
        self.assertEqual(recs["ADR-001"].errors, [])
        self.assertEqual(recs["ADR-001"].affects, ["src/**"])
        for bad in ("ADR-002", "ADR-003"):
            self.assertEqual(len(recs[bad].errors), 1)
            self.assertIn("cannot read", recs[bad].errors[0]["message"])

    @needs_full_match
    def test_match_skips_an_unreadable_adr_and_reports_it(self):
        recs = self.corpus_with_unreadable()
        r = aa.match(list(recs.values()), ["src/x.py"])
        self.assertEqual([m["id"] for m in r["matched"]], ["ADR-001"])
        self.assertEqual([e["file"] for e in r["errors"]], ["docs/adr/adr-002-dir.md", "docs/adr/adr-003-link.md"])

    def test_no_adr_dir_is_an_empty_corpus(self):
        shutil.rmtree(self.repo.path / "docs/adr")
        self.assertEqual(self.repo.corpus(), [])

    def test_title_and_decision(self):
        rec = self.one("adr-012-a.md", adr("ADR-012: Tokens are opaque", decision="Issue opaque tokens\nand keep claims server-side."))
        self.assertEqual(rec.title, "ADR-012: Tokens are opaque")
        self.assertEqual(rec.decision, "Issue opaque tokens and keep claims server-side.")

    def test_missing_decision_is_empty(self):
        rec = self.one("adr-013-a.md", "# ADR-013: No decision\n\n## Context\n\nx\n")
        self.assertEqual(rec.decision, "")

    def test_affects_items_split_on_middle_dot(self):
        rec = self.one("adr-014-a.md", adr("ADR-014: A", header="- **Affects:** app/Domain/** · routes/api.php\n- **Related:** ADR-001\n"))
        self.assertEqual(rec.affects, ["app/Domain/**", "routes/api.php"])
        self.assertEqual(rec.affects_line, 3)
        self.assertEqual(rec.errors, [])

    def test_no_affects_line(self):
        rec = self.one("adr-015-a.md", adr("ADR-015: A"))
        self.assertEqual(rec.affects, [])
        self.assertIsNone(rec.affects_line)

    def test_affects_after_the_first_section_is_not_a_header_label(self):
        rec = self.one("adr-016-a.md", adr("ADR-016: A", rest="\n- **Affects:** app/**\n"))
        self.assertEqual(rec.affects, [])

    def test_parse_errors_carry_file_and_line(self):
        cases = {
            "leading slash": "- **Affects:** /app/**\n",
            "dot-dot": "- **Affects:** app/../secret/**\n",
            "empty item": "- **Affects:** app/** ·  · lib/**\n",
            "second line": "- **Affects:** app/**\n- **Affects:** lib/**\n",
        }
        for n, (why, header) in enumerate(cases.items(), start=20):
            with self.subTest(why):
                rec = self.one(f"adr-0{n}-a.md", adr(f"ADR-0{n}: A", header=header))
                self.assertTrue(rec.errors, why)
                err = rec.errors[0]
                self.assertEqual(err["file"], f"docs/adr/adr-0{n}-a.md")
                self.assertGreaterEqual(err["line"], 3)
                self.assertTrue(err["message"])

    def test_canonical_full_and_partial_supersession(self):
        full = self.one("adr-030-a.md", adr("ADR-030: A", header="> **Superseded by:** ADR-031\n"))
        part = self.one("adr-032-a.md", adr("ADR-032: A", header="> **Superseded by:** ADR-031 (partial)\n"))
        self.assertTrue(full.fully_superseded)
        self.assertEqual(full.superseded_by, [("031", False)])
        self.assertFalse(part.fully_superseded)
        self.assertEqual(part.superseded_by, [("031", True)])

    def test_legacy_status_field_counts_as_full_supersession(self):
        for n, status in ((40, "Superseded by ADR-041"), (42, "Deprecated")):
            with self.subTest(status):
                rec = self.one(f"adr-0{n}-a.md", adr(f"ADR-0{n}: A", header=f"**Status:** {status}\n"))
                self.assertTrue(rec.fully_superseded)
                self.assertEqual(rec.legacy_status, status)

    def test_legacy_status_section_counts_as_full_supersession(self):
        rec = self.one("adr-043-a.md", "# ADR-043: A\n\n## Status\n\nDeprecated\n\n## Decision\n\nX.\n")
        self.assertTrue(rec.fully_superseded)

    def test_accepted_legacy_status_is_live(self):
        rec = self.one("adr-044-a.md", adr("ADR-044: A", header="**Status:** Accepted\n"))
        self.assertFalse(rec.fully_superseded)

    def test_status_that_supersedes_another_is_live(self):
        for n, text in (("45", adr("ADR-045: A", header="**Status:** Accepted, supersedes ADR-003\n")),
                        ("46", "# ADR-046: A\n\n## Status\n\nAccepted. Supersedes ADR-012\n\n## Decision\n\nX.\n")):
            with self.subTest(n=n):
                self.assertFalse(self.one(f"adr-0{n}-a.md", text).fully_superseded)

    def test_c_quoted_and_edge_spaced_names_are_read_as_git_meant_them(self):
        text = '"src/a\\"b.py"\n src/edge.py \n"src/\\320\\266.py"\nsrc/ж.py\r\n\n'
        self.assertEqual(aa.path_list(text), ['src/a"b.py', " src/edge.py ", "src/ж.py", "src/ж.py"])

    def test_supersedes_numbers(self):
        text = "# ADR-050: A\n\n> **Supersedes:** ADR-001 · ADR-002 (partial) — token refresh only\n"
        self.assertEqual(aa.supersedes_numbers(text), {"1", "2"})

    def test_fixture_corpus_matches_the_doctor_reading(self):
        recs = {r.id: r for r in aa.load_corpus(CORPUS)}
        self.assertEqual(sorted(recs), ["ADR-001", "ADR-002", "ADR-003", "ADR-004", "ADR-005"])
        self.assertTrue(recs["ADR-001"].fully_superseded)
        self.assertFalse(recs["ADR-002"].fully_superseded)
        self.assertFalse(recs["ADR-003"].fully_superseded)
        self.assertTrue(recs["ADR-004"].fully_superseded)
        self.assertTrue(recs["ADR-005"].fully_superseded)


class HeaderAffectsTest(unittest.TestCase):
    """`Affects` of a header that is not an ADR's: a debt entry, whose file name carries no ADR number."""

    DEBT = "docs/techdebt/2026-11-08-x.md"

    def lines(self, header):
        return f"# Debt\n\n{header}- **Filed:** 2026-11-08\n\n## Context\n\n- **Affects:** prose/**\n".split("\n")

    def test_globs_and_line_of_a_debt_file(self):
        got = aa.parse_header_affects(self.DEBT, self.lines("- **Affects:** skills/seo/** · hooks/x.py\n"))
        self.assertEqual(got, (["skills/seo/**", "hooks/x.py"], 3, []))

    def test_none_is_an_empty_list_not_a_glob(self):
        for value in ("none", "None", "NONE"):
            with self.subTest(value):
                self.assertEqual(aa.parse_header_affects(self.DEBT, self.lines(f"- **Affects:** {value}\n")), ([], 3, []))

    def test_none_next_to_another_item_is_an_error_and_never_a_glob(self):
        for value, globs in (("none · src/**", ["src/**"]), ("src/** · None", ["src/**"]), ("none · none", [])):
            with self.subTest(value):
                got, line, errors = aa.parse_header_affects(self.DEBT, self.lines(f"- **Affects:** {value}\n"))
                self.assertEqual((got, line), (globs, 3))
                self.assertEqual([(e["line"], e["message"][:6]) for e in errors], [(3, "`none`")])

    def test_no_affects_line(self):
        self.assertEqual(aa.parse_header_affects(self.DEBT, self.lines("")), ([], None, []))

    def test_errors_are_the_adr_grammar_errors(self):
        globs, line, errors = aa.parse_header_affects(self.DEBT, self.lines("- **Affects:** /abs/** · lib/**\n"))
        self.assertEqual(line, 3)
        self.assertEqual(errors, [{"file": self.DEBT, "line": 3,
                                   "message": "'/abs/**' starts with `/`; globs are relative to the repo root"}])

    def test_line_numbers_follow_the_first_line_of_the_slice(self):
        # A living-log item hands over the lines under its `###` heading, not the file from the top.
        item = ["- **Affects:** a/**", "- **Affects:** b/**"]
        globs, line, errors = aa.parse_header_affects(self.DEBT, item, first_line=40)
        self.assertEqual((globs, line), (["a/**"], 40))
        self.assertEqual([e["line"] for e in errors], [41])


def cli(*argv, stdin=""):
    out = io.StringIO()
    with redirect_stdout(out), mock.patch("sys.stdin", io.StringIO(stdin)):
        code = aa.main(list(argv))
    return code, out.getvalue()


def match_fixture(repo):
    w = repo.write
    w("docs/adr/adr-001-identity.md", adr("ADR-001: Identity", header="- **Affects:** app/Domain/Identity/**\n", decision="Bind scope to the request."))
    w("docs/adr/adr-002-app.md", adr("ADR-002: App", header="- **Affects:** app/**\n"))
    w("docs/adr/adr-003-unmarked.md", adr("ADR-003: Unmarked"))
    w("docs/adr/adr-004-dead.md", adr("ADR-004: Dead", header="> **Superseded by:** ADR-005\n\n- **Affects:** app/**\n"))
    w("docs/adr/adr-005-partial.md", adr("ADR-005: Partial", header="> **Superseded by:** ADR-006 (partial)\n\n- **Affects:** routes/api.php\n"))
    w("docs/adr/adr-007-broken.md", adr("ADR-007: Broken", header="- **Affects:** /app/**\n"))


class ExitCodeTest(unittest.TestCase):
    """Callers skip ADR selection on code 3 only; code 2 is a broken call they must surface."""

    def setUp(self):
        self.repo = Repo()
        match_fixture(self.repo)

    def tearDown(self):
        self.repo.close()

    def run_cli(self, *argv):
        err = io.StringIO()
        with redirect_stderr(err):
            code, _ = cli(*argv)
        return code, err.getvalue()

    def test_old_python_has_its_own_code_on_every_subcommand(self):
        repo = str(self.repo.path)
        for argv in (("match", "--repo", repo, "app/x.php"), ("lint", "--repo", repo), ("suggest", "--repo", repo)):
            with self.subTest(argv[0]), mock.patch.object(aa.sys, "version_info", (3, 12, 0, "final", 0)):
                code, err = self.run_cli(*argv)
                self.assertEqual(code, aa.EXIT_OLD_PYTHON)
                self.assertIn("Python 3.13+ required", err)
        self.assertNotEqual(aa.EXIT_OLD_PYTHON, aa.EXIT_USAGE)

    def test_usage_error_is_not_old_python(self):
        code, _ = self.run_cli("match", "--repo", str(self.repo.path), "--no-such-option", "app/x.php")
        self.assertEqual(code, aa.EXIT_USAGE)

    def test_unreadable_paths_file_is_not_old_python(self):
        # Paths are read before matching starts, so this holds below 3.13 as well.
        code, err = self.run_cli("match", "--repo", str(self.repo.path), "--paths-in", str(self.repo.path / "missing.md"))
        self.assertEqual(code, aa.EXIT_USAGE)
        self.assertIn("cannot read", err)


class ExtractPathsTest(unittest.TestCase):
    def test_extract_paths_keeps_non_ascii_and_drops_a_bare_dot_slash(self):
        self.assertEqual(aa.extract_paths("Create `src/тест/a.py` under ./ today."), ["src/тест/a.py"])

    def test_extract_paths(self):
        text = (
            "## Project Structure\n\n```text\napp/Domain/Identity/\n├── User.php\n```\n"
            "- [ ] T001 [P] [US1] Create `app/Http/Guard.php`, see `routes/api.php:42`.\n"
            "Docs: https://example.com/a/b and /etc/hosts and ~/notes/x.md; also lib/new_file.py.\n"
        )
        self.assertEqual(aa.extract_paths(text),
                         ["app/Domain/Identity/", "app/Http/Guard.php", "lib/new_file.py", "routes/api.php"])


@needs_full_match
class MatchTest(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()
        match_fixture(self.repo)

    def tearDown(self):
        self.repo.close()

    def match(self, *paths):
        return aa.match(self.repo.corpus(), list(paths))

    def ids(self, result):
        return [m["id"] for m in result["matched"]]

    def test_glob_covers_path(self):
        r = self.match("app/Domain/Identity/User.php")
        first = r["matched"][0]
        self.assertEqual(first["id"], "ADR-001")
        self.assertEqual(first["globs"], ["app/Domain/Identity/**"])
        self.assertEqual(first["paths"], ["app/Domain/Identity/User.php"])
        self.assertEqual(first["decision"], "Bind scope to the request.")
        self.assertEqual(first["file"], "docs/adr/adr-001-identity.md")
        self.assertEqual(first["title"], "ADR-001: Identity")

    def test_counters(self):
        r = self.match("app/x.php")
        self.assertEqual(r["unmarked"], 1)
        self.assertEqual(r["superseded_skipped"], 1)
        self.assertNotIn("ADR-004", self.ids(r))

    def test_partial_supersession_participates(self):
        self.assertEqual(self.ids(self.match("routes/api.php")), ["ADR-005"])

    def test_broken_adr_is_reported_not_matched(self):
        r = self.match("app/x.php")
        self.assertNotIn("ADR-007", self.ids(r))
        self.assertIn("ADR-002", self.ids(r))
        self.assertEqual([(e["file"], e["line"]) for e in r["errors"]], [("docs/adr/adr-007-broken.md", 3)])

    def test_glob_semantics(self):
        repo = Repo()
        try:
            repo.write("docs/adr/adr-001-a.md", adr("ADR-001: A", header="- **Affects:** app/**/b.php · lib/*.php\n"))
            corpus = repo.corpus()
            hit = lambda p: bool(aa.match(corpus, [p])["matched"])
            self.assertTrue(hit("app/b.php"), "** spans zero segments")
            self.assertTrue(hit("app/x/y/b.php"))
            self.assertFalse(hit("x/app/b.php"), "anchored at the repo root")
            self.assertTrue(hit("lib/a.php"))
            self.assertFalse(hit("lib/sub/a.php"), "* stays inside one segment")
            self.assertFalse(hit("lib/a.PHP"), "case-sensitive")
        finally:
            repo.close()

    def test_rank_by_prefix_then_count_then_number(self):
        repo = Repo()
        try:
            w = repo.write
            w("docs/adr/adr-010-wide.md", adr("ADR-010: W", header="- **Affects:** app/**\n"))
            w("docs/adr/adr-011-narrow.md", adr("ADR-011: N", header="- **Affects:** app/Domain/**\n"))
            w("docs/adr/adr-012-src.md", adr("ADR-012: S", header="- **Affects:** src/**\n"))
            w("docs/adr/adr-013-lib.md", adr("ADR-013: L", header="- **Affects:** lib/**\n"))
            w("docs/adr/adr-014-twin.md", adr("ADR-014: T", header="- **Affects:** lib/**\n"))
            r = aa.match(repo.corpus(), ["app/Domain/X.php", "src/a.py", "src/b.py", "lib/x.py"])
            # prefix `app/Domain` beats `app`; among the 3-char prefixes two paths beat one; then newer first.
            self.assertEqual(self.ids(r), ["ADR-011", "ADR-012", "ADR-014", "ADR-013", "ADR-010"])
            self.assertEqual([m["rank"] for m in r["matched"]], [1, 2, 3, 4, 5])
        finally:
            repo.close()

    def test_lists_are_sorted_and_output_repeats_byte_for_byte(self):
        repo = Repo()
        try:
            repo.write("docs/adr/adr-001-a.md", adr("ADR-001: A", header="- **Affects:** src/** · lib/**\n"))
            paths = ["src/z.py", "lib/b.py", "src/a.py"]
            one = aa.match(repo.corpus(), paths)
            self.assertEqual(one["matched"][0]["globs"], ["lib/**", "src/**"])
            self.assertEqual(one["matched"][0]["paths"], ["lib/b.py", "src/a.py", "src/z.py"])
            two = aa.match(repo.corpus(), list(reversed(paths)))
            self.assertEqual(json.dumps(one, ensure_ascii=False), json.dumps(two, ensure_ascii=False))
        finally:
            repo.close()

    def test_directory_inputs_match_both_ways(self):
        self.assertIn("ADR-001", self.ids(self.match("app/Domain/Identity/")))
        self.assertIn("ADR-001", self.ids(self.match("app/Domain/")), "directory contains the glob's prefix")
        self.assertIn("ADR-002", self.ids(self.match("app/Domain/")), "glob's prefix contains the directory")
        self.assertEqual(self.ids(self.match("lib/")), [])

    def test_directory_inputs_follow_the_literal_prefix_only(self):
        # Deliberate over-selection: only fixed parts are compared, so a prefixless glob nests with
        # every directory and `*` depth is not checked.
        repo = Repo()
        try:
            repo.write("docs/adr/adr-001-a.md", adr("ADR-001: A", header="- **Affects:** *.md\n"))
            repo.write("docs/adr/adr-002-b.md", adr("ADR-002: B", header="- **Affects:** app/*.php\n"))
            ids = lambda p: [m["id"] for m in aa.match(repo.corpus(), [p])["matched"]]
            self.assertEqual(ids("src/"), ["ADR-001"])
            self.assertEqual(ids("app/Domain/"), ["ADR-002", "ADR-001"])
            self.assertEqual(ids("ap/"), ["ADR-001"], "nesting is checked on a segment boundary")
        finally:
            repo.close()

    def test_no_adr_dir(self):
        shutil.rmtree(self.repo.path / "docs/adr")
        r = self.match("app/x.php")
        self.assertEqual(r, {"adr_dir": "docs/adr", "matched": [], "unmarked": 0, "superseded_skipped": 0, "errors": []})

    def test_cli_sources_combine_and_dedupe(self):
        listing = self.repo.write("paths.txt", "app/Domain/Identity/User.php\nroutes/api.php\n")
        plan = self.repo.write("plan.md", "Touches `routes/api.php` only.\n")
        code, out = cli("match", "--repo", str(self.repo.path), "app/x.php", "--paths-from", str(listing),
                        "--paths-in", str(plan), "-", stdin="app/x.php\n")
        self.assertEqual(code, 0)
        r = json.loads(out)
        self.assertEqual(self.ids(r), ["ADR-001", "ADR-005", "ADR-002"])
        self.assertEqual(r["matched"][2]["paths"], ["app/Domain/Identity/User.php", "app/x.php"])


@needs_full_match
class DeadByDiffTest(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()
        w = self.repo.write
        w("docs/adr/adr-001-old.md", adr("ADR-001: Old", header="- **Affects:** old/** · src/**\n"))
        w("docs/adr/adr-002-gone.md", adr("ADR-002: Gone", header="- **Affects:** gone/**\n"))
        w("docs/adr/adr-003-shared.md", adr("ADR-003: Shared", header="- **Affects:** lib/**\n"))
        w("docs/adr/adr-004-dead.md", adr("ADR-004: Dead", header="> **Superseded by:** ADR-001\n\n- **Affects:** old/**\n"))

    def tearDown(self):
        self.repo.close()

    def test_glob_killed_by_the_diff(self):
        tracked = {"src/a.py", "lib/b.py"}
        got = aa.dead_by_diff(self.repo.corpus(), ["old/x.py", "old/y.py", "src/a.py"], tracked)
        self.assertEqual(got, [{"id": "ADR-001", "file": "docs/adr/adr-001-old.md", "line": 3,
                                "glob": "old/**", "was": ["old/x.py", "old/y.py"]}])

    def test_glob_dead_before_the_diff_is_not_reported(self):
        self.assertEqual(aa.dead_by_diff(self.repo.corpus(), ["src/a.py"], {"src/a.py"}), [])

    def test_glob_still_covering_a_file_is_not_dead(self):
        got = aa.dead_by_diff(self.repo.corpus(), ["lib/removed.py"], {"lib/b.py"})
        self.assertEqual(got, [])


class TrackedFilesTest(unittest.TestCase):
    def setUp(self):
        r = self.repo = Repo(git=True)
        r.write("src/a.py", "a")
        r.write("src/ж/b.py", "b")
        r.write("old/x.py", "x")
        r.commit()

    def tearDown(self):
        self.repo.close()

    def test_worktree_drops_a_file_removed_without_git_rm(self):
        (self.repo.path / "old/x.py").unlink()
        self.repo.write("new/y.py", "y")
        self.assertEqual(aa.tracked_files(self.repo.path), {"src/a.py", "src/ж/b.py", "new/y.py"})
        self.assertIn("old/x.py", aa.tracked_files(self.repo.path, "index"))
        self.assertNotIn("new/y.py", aa.tracked_files(self.repo.path, "index"))

    def test_commit_state_is_the_tree_of_the_revision(self):
        self.repo.run("rm", "-q", "old/x.py")
        self.assertIn("old/x.py", aa.tracked_files(self.repo.path, "commit"))
        self.assertNotIn("old/x.py", aa.tracked_files(self.repo.path, "index"))

    def test_non_ascii_names_arrive_unquoted(self):
        for state in ("worktree", "index", "commit"):
            self.assertIn("src/ж/b.py", aa.tracked_files(self.repo.path, state), state)

    @needs_full_match
    def test_a_glob_over_a_non_ascii_path_is_live(self):
        self.repo.write("docs/adr/adr-001-a.md", adr("ADR-001: A", header="- **Affects:** src/ж/**\n"))
        self.assertEqual(aa.lint(self.repo.path), [])


@needs_full_match
class LintTest(unittest.TestCase):
    def setUp(self):
        r = self.repo = Repo(git=True)
        r.write("src/a.py", "a")
        r.write("docs/adr/adr-001-a.md", adr("ADR-001: A", header="- **Affects:** src/** · gone/**\n"))
        r.write("docs/adr/adr-002-b.md", adr("ADR-002: B", header="- **Affects:** /abs/**\n"))
        r.write("docs/adr/adr-003-c.md", adr("ADR-003: C", header="> **Superseded by:** ADR-001\n\n- **Affects:** old/**\n"))
        r.commit()

    def tearDown(self):
        self.repo.close()

    def test_findings(self):
        self.assertEqual(aa.lint(self.repo.path), [
            "docs/adr/adr-001-a.md:3: dead glob 'gone/**' matches no tracked file",
            "docs/adr/adr-002-b.md:3: '/abs/**' starts with `/`; globs are relative to the repo root",
        ])

    def test_cli_exit_codes(self):
        code, out = cli("lint", "--repo", str(self.repo.path))
        self.assertEqual(code, aa.EXIT_FINDINGS)
        self.assertEqual(len(out.strip().splitlines()), 2)
        for f in ("docs/adr/adr-001-a.md", "docs/adr/adr-002-b.md"):
            (self.repo.path / f).unlink()
        self.assertEqual(cli("lint", "--repo", str(self.repo.path)), (0, ""))

    def test_no_adr_dir(self):
        shutil.rmtree(self.repo.path / "docs/adr")
        self.assertEqual(cli("lint", "--repo", str(self.repo.path)), (0, ""))


@needs_full_match
class SuggestTest(unittest.TestCase):
    def setUp(self):
        r = self.repo = Repo(git=True)
        r.write("README.md", "x")
        r.commit("init")
        r.write("lib/pricing.py", "p")
        r.write("docs/specs/billing.md", "Totals live in `app/Billing/Totals.php`.\n")
        r.write("app/Billing/Totals.php", "t")
        r.commit("billing base")
        r.write("docs/adr/adr-001-billing.md", adr("ADR-001: Billing", header="- **Related:** docs/specs/billing.md · ADR-004\n",
                                                   rest="Prices come from `lib/pricing.py`; `legacy/rates.py` is long gone.\n"))
        r.write("app/Billing/Invoice.php", "i")
        r.commit("ADR-001 with its implementation")
        r.write("docs/adr/adr-002-marked.md", adr("ADR-002: Marked", header="- **Affects:** app/**\n"))
        r.write("docs/adr/adr-003-dead.md", adr("ADR-003: Dead", header="> **Superseded by:** ADR-001\n"))
        r.write("docs/adr/adr-004-bare.md", adr("ADR-004: Bare"))
        r.commit("more ADRs")
        for i in range(2):
            r.write("app/Billing/Invoice.php", f"i{i}")
            r.commit(f"touch invoice {i}")

    def tearDown(self):
        self.repo.close()

    def suggest(self, **kw):
        return aa.suggest(self.repo.path, **kw)

    def test_candidates_carry_source_and_current_matches(self):
        first = self.suggest()[0]
        self.assertEqual(first["id"], "ADR-001")
        self.assertEqual(first["file"], "docs/adr/adr-001-billing.md")
        self.assertEqual(first["candidates"], [
            {"glob": "app/Billing/**", "source": "commit", "matches_now": 2},
            {"glob": "lib/**", "source": "adr-text", "matches_now": 1},
        ])

    def test_names_with_spaces_and_non_ascii_survive_the_history_read(self):
        r = self.repo
        r.write("docs/adr/adr-005-pay.md", adr("ADR-005: Pay"))
        r.write("app/Pay Roll/Расчёт.php", "x")
        r.commit("ADR-005 with its implementation")
        pay = next(s for s in self.suggest() if s["id"] == "ADR-005")
        self.assertEqual(pay["candidates"], [{"glob": "app/Pay Roll/**", "source": "commit", "matches_now": 1}])
        self.assertEqual(pay["churn_90d"], 1, "the one commit touching the named file, read whole despite the space")

    def test_glob_matching_nothing_is_not_offered(self):
        globs = [c["glob"] for c in self.suggest()[0]["candidates"]]
        self.assertNotIn("legacy/**", globs, "a glob born dead fails the contract test at once")

    def test_path_index_selects_by_prefix(self):
        idx = aa.PathIndex(["app.php", "app/a.php", "app/x/b.php", "apple/c.php", "lib/d.py"])
        self.assertEqual(idx.matching("app/**"), ["app/a.php", "app/x/b.php"])
        self.assertEqual(idx.matching("app/*.php"), ["app/a.php"])
        self.assertEqual(idx.matching("app.php"), ["app.php"])
        self.assertEqual(idx.matching("**/*.py"), ["lib/d.py"])

    def test_related_spec_is_a_source(self):
        r = self.repo
        r.write("docs/specs/export.md", "Export lives in `src/export/csv.py`.\n")
        r.write("src/export/csv.py", "c")
        r.commit("export code first")
        r.write("docs/adr/adr-005-export.md", adr("ADR-005: Export", header="- **Related:** docs/specs/export.md\n"))
        r.commit("ADR-005 alone")
        (got,) = [s for s in self.suggest() if s["id"] == "ADR-005"]
        self.assertEqual(got["candidates"], [{"glob": "src/export/**", "source": "related-spec", "matches_now": 1}])

    def test_order_by_churn_then_newer_first(self):
        got = self.suggest()
        self.assertEqual([s["id"] for s in got], ["ADR-001", "ADR-004"])
        self.assertGreater(got[0]["churn_90d"], 0)
        self.assertEqual(got[1]["churn_90d"], 0)
        self.assertEqual(got[1]["candidates"], [])

    def test_marked_and_superseded_are_left_out(self):
        ids = {s["id"] for s in self.suggest()}
        self.assertNotIn("ADR-002", ids)
        self.assertNotIn("ADR-003", ids)

    def test_limit(self):
        self.assertEqual([s["id"] for s in self.suggest(limit=1)], ["ADR-001"])

    def test_no_adr_dir(self):
        shutil.rmtree(self.repo.path / "docs/adr")
        self.assertEqual(self.suggest(), [])

    def test_cli(self):
        code, out = cli("suggest", "--repo", str(self.repo.path), "--limit", "1")
        self.assertEqual(code, 0)
        self.assertEqual([s["id"] for s in json.loads(out)], ["ADR-001"])


if __name__ == "__main__":
    unittest.main()
