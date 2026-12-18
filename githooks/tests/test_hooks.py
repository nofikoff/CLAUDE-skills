"""The hooks of githooks/ run by real git through core.hooksPath, as ~/.claude wires them.

githooks/README.md §Hooks. Synthetic values only; a gitleaks-shaped key is assembled at run time so this
file never holds one.
"""
import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOKS = Path(__file__).resolve().parents[1]
GITLEAKS = shutil.which("gitleaks")
DENYLIST = "(?<![A-Za-z0-9])acmecorp(?![A-Za-z0-9])\twork-acme\temployer\n"
NAME = "acmecorp"
SECRET = "syntheticvalue0042probe"
SCISSORS = "# ------------------------ >8 ------------------------"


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


def shaped_key():
    rng = random.Random(22)
    return "AKIA" + "".join(rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ234567") for _ in range(16))


class HookCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="leakscan-hooks-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.denylist = self.tmp / "denylist.tsv"
        self.denylist.write_text(DENYLIST, encoding="utf-8")
        self.secrets = self.tmp / "fake.env"
        self.secrets.write_text(f"PROBE_VALUE={SECRET}\n", encoding="utf-8")
        self.env = clean_env(LEAKSCAN_DENYLIST=str(self.denylist), LEAKSCAN_SECRETS=str(self.secrets))
        self.repo = self.tmp / "repo"
        self.git("init", "-q", "-b", "main", str(self.repo), cwd=self.tmp)
        (self.repo / "README.txt").write_text("base\n", encoding="utf-8")
        self.git("add", "README.txt")
        self.git("commit", "-q", "-m", "base")
        self.git("config", "core.hooksPath", str(HOOKS))

    def run_git(self, *args, cwd=None, env=None):
        return subprocess.run(["git", *args], cwd=str(cwd or self.repo), env=env or self.env,
                              capture_output=True, text=True, encoding="utf-8", timeout=120)

    def git(self, *args, cwd=None, env=None):
        p = self.run_git(*args, cwd=cwd, env=env)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return p.stdout.strip()

    def stage(self, rel, text):
        (self.repo / rel).write_text(text, encoding="utf-8")
        self.git("add", rel)

    def assertRefused(self, p, *absent):
        self.assertNotEqual(p.returncode, 0, p.stdout + p.stderr)
        for value in absent:
            self.assertNotIn(value, p.stdout + p.stderr)

    def env_without_gitleaks(self):
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        for tool in ("git", "bash", "env", "sed"):
            os.symlink(shutil.which(tool), str(bin_dir / tool))
        os.symlink(sys.executable, str(bin_dir / "python3"))
        return dict(self.env, PATH=str(bin_dir))

    def assertHooksWired(self):
        """What a command that runs no hook brings in is a limit only while `core.hooksPath` holds: the same
        repository refuses the same line through `git commit`. gitleaks is stubbed, so the refusal is leakscan's."""
        stub = self.tmp / "stub-bin"
        stub.mkdir(exist_ok=True)
        (stub / "gitleaks").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        os.chmod(str(stub / "gitleaks"), 0o755)
        self.stage("wired.txt", f"call {NAME}\n")
        p = self.run_git("commit", "-q", "-m", "probe", env=dict(self.env, PATH=f"{stub}{os.pathsep}{os.environ['PATH']}"))
        self.assertRefused(p, NAME)
        self.assertIn("wired.txt:1: employer → work-acme", p.stdout + p.stderr)


class HookFilesTest(unittest.TestCase):
    def test_hooks_are_executable(self):
        for name in ("pre-commit", "pre-merge-commit", "commit-msg", "pre-push"):
            self.assertTrue(os.access(str(HOOKS / name), os.X_OK), name)


class HooksDocTest(unittest.TestCase):
    """CLAUDE.md says which commits the hooks see: `grep -n 'The hooks of .githooks/' CLAUDE.md`. The sentence is
    held to githooks/README.md §Limits, and each command it lists is run through real git in ArchiveTransferTest
    and FastForwardTest below."""

    COMMANDS = ("`cherry-pick`", "`revert`", "`rebase`", "`am`", "`commit-tree`", "fast-forward")
    SEEN = ("`git commit`", "`git merge`", "`git pull`", "without conflict")

    def claude_sentence(self):
        text = (HOOKS.parent / "CLAUDE.md").read_text(encoding="utf-8")
        lines = [line for line in text.splitlines() if "The hooks of `githooks/`" in line]
        self.assertEqual(len(lines), 1, "CLAUDE.md: one sentence about what the hooks check")
        start = lines[0].index("The hooks of `githooks/`")
        return lines[0][start:].split(" A refusal")[0]

    def readme_limits(self):
        text = (HOOKS / "README.md").read_text(encoding="utf-8")
        self.assertIn("\n## Limits\n", text)
        return text.split("\n## Limits\n", 1)[1].split("\n## ", 1)[0]

    def test_claude_md_names_what_the_hooks_see_and_what_they_do_not(self):
        sentence = self.claude_sentence()
        for token in self.SEEN + self.COMMANDS:
            self.assertIn(token, sentence)
        self.assertNotIn("every commit", sentence)

    def test_claude_md_points_at_the_limits_section_of_the_readme(self):
        self.assertIn("`githooks/README.md` §Limits", self.claude_sentence())
        self.assertIn("## Limits", (HOOKS / "README.md").read_text(encoding="utf-8"))

    def test_readme_limits_say_the_same(self):
        limits = self.readme_limits()
        for token in ("`git commit`", "`git merge`", "`git pull`", "without a conflict") + self.COMMANDS:
            self.assertIn(token, limits)


@unittest.skipUnless(GITLEAKS, "gitleaks not installed")
class CommitHooksTest(HookCase):
    def test_clean_commit_passes(self):
        self.stage("a.txt", "clean line\n")
        self.git("commit", "-q", "-m", "clean")

    def test_denylisted_line_is_refused_by_pre_commit(self):
        self.stage("a.txt", "call acmecorp\n")
        p = self.run_git("commit", "-q", "-m", "probe")
        self.assertRefused(p, NAME)
        self.assertIn("a.txt:1: employer → work-acme", p.stdout + p.stderr)

    def test_denylisted_path_is_refused(self):
        self.stage("acmecorp.md", "clean\n")
        p = self.run_git("commit", "-q", "-m", "probe")
        self.assertRefused(p, NAME)
        self.assertIn("<work-acme>.md: path: employer → work-acme", p.stdout + p.stderr)

    # git calls a text file binary when .gitattributes says `-diff` or `binary`; its added lines are still read.
    def test_denylisted_line_of_a_text_file_marked_not_diffable_is_refused(self):
        self.stage(".gitattributes", "*.svg -diff\n")
        self.stage("a.svg", f"<svg><!-- {NAME} --></svg>\n")
        p = self.run_git("commit", "-q", "-m", "probe")
        self.assertRefused(p, NAME)
        self.assertIn("a.svg:1: employer → work-acme", p.stdout + p.stderr)

    def test_denylisted_message_is_refused_by_commit_msg(self):
        p = self.run_git("commit", "-q", "--allow-empty", "-m", "asked acmecorp")
        self.assertRefused(p, NAME)
        self.assertIn("employer → work-acme", p.stdout + p.stderr)

    def test_key_shape_is_refused_by_gitleaks(self):
        key = shaped_key()
        self.stage("s.txt", f'aws_access_key_id = "{key}"\n')
        p = self.run_git("commit", "-q", "-m", "probe")
        self.assertRefused(p, key)

    def test_key_shape_in_message_is_refused_by_gitleaks(self):
        key = shaped_key()
        p = self.run_git("commit", "-q", "--allow-empty", "-m", f"aws_access_key_id = {key}")
        self.assertRefused(p, key)

    # `commit -m` and `commit -F` keep '#'-led lines (cleanup=whitespace), so they are message text.
    def test_denylisted_comment_line_of_the_message_is_refused(self):
        p = self.run_git("commit", "-q", "--allow-empty", "-m", "subject", "-m", "# asked acmecorp")
        self.assertRefused(p, NAME)
        self.assertIn("employer → work-acme", p.stdout + p.stderr)

    def test_real_key_value_on_a_comment_line_is_refused(self):
        p = self.run_git("commit", "-q", "--allow-empty", "-m", "subject", "-m", f"# {SECRET}")
        self.assertRefused(p, SECRET)
        self.assertIn("secret → PROBE_VALUE", p.stdout + p.stderr)

    def test_key_shape_on_a_comment_line_is_refused_by_gitleaks(self):
        key = shaped_key()
        p = self.run_git("commit", "-q", "--allow-empty", "-m", f"# aws_access_key_id = {key}")
        self.assertRefused(p, key)

    # A scissors line typed into `-m` stays in the message; the lines below it are message text.
    def test_denylisted_line_below_a_hand_written_scissors_line_is_refused(self):
        p = self.run_git("commit", "-q", "--allow-empty", "-m", "subject", "-m", SCISSORS, "-m", f"asked {NAME}")
        self.assertRefused(p, NAME)
        self.assertIn("employer → work-acme", p.stdout + p.stderr)

    def test_key_shape_below_a_hand_written_scissors_line_is_refused_by_gitleaks(self):
        key = shaped_key()
        p = self.run_git("commit", "-q", "--allow-empty", "-m", "subject", "-m", SCISSORS,
                         "-m", f"aws_access_key_id = {key}")
        self.assertRefused(p, key)
        self.assertNotIn("leakscan:", p.stdout + p.stderr)

    def test_editor_template_and_verbose_diff_pass(self):
        # gitleaks stdin has no path, so a key allowlisted by path in the `-v` diff would be refused if the
        # hook read past the scissors; the template's '#' lines above them must not refuse either.
        self.stage(".gitleaks.toml", "[extend]\nuseDefault = true\n\n[[allowlists]]\n"
                                     "paths = ['''(^|/)fixture\\.txt$''']\n")
        self.stage("fixture.txt", f'aws_access_key_id = "{shaped_key()}"\n')
        editor = self.tmp / "editor.sh"
        editor.write_text('#!/bin/sh\nprintf \'subject\\n\' | cat - "$1" > "$1.new" && mv "$1.new" "$1"\n',
                          encoding="utf-8")
        os.chmod(str(editor), 0o755)
        self.git("commit", "-q", "-v", env=dict(self.env, GIT_EDITOR=str(editor)))
        self.assertEqual(self.git("log", "-1", "--format=%s"), "subject")

    def test_verbose_diff_after_an_editor_that_writes_crlf_is_read_as_message(self):
        # The scissors line then ends in "\r": git cuts nothing and commits the diff as message text, removed
        # lines included, so the hooks read it too (an LF message is the test above).
        self.stage("old.txt", f"call {NAME}\n")
        self.git("commit", "-q", "--no-verify", "-m", "old")
        self.git("rm", "-q", "old.txt")
        editor = self.tmp / "crlf-editor.sh"
        editor.write_text('#!/bin/sh\nprintf \'subject\\n\' | cat - "$1" | awk \'{ printf "%s\\r\\n", $0 }\' '
                          '> "$1.new" && mv "$1.new" "$1"\n', encoding="utf-8")
        os.chmod(str(editor), 0o755)
        p = self.run_git("commit", "-q", "-v", env=dict(self.env, GIT_EDITOR=str(editor)))
        self.assertRefused(p, NAME)
        self.assertIn("employer → work-acme", p.stdout + p.stderr)

    def test_real_key_value_is_refused(self):
        self.stage("v.txt", f"{SECRET}\n")
        p = self.run_git("commit", "-q", "-m", "probe")
        self.assertRefused(p, SECRET)
        self.assertIn("v.txt:1: secret → PROBE_VALUE", p.stdout + p.stderr)

    def test_without_denylist_only_secrets_are_checked(self):
        self.stage("a.txt", "call acmecorp\n")
        env = clean_env(LEAKSCAN_DENYLIST=str(self.tmp / "absent.tsv"), LEAKSCAN_SECRETS=str(self.secrets))
        self.git("commit", "-q", "-m", "ok", env=env)


@unittest.skipUnless(GITLEAKS, "gitleaks not installed")
class LinkedWorktreeHooksTest(HookCase):
    """~/.claude keeps `private/` and `.env` untracked and wires a relative `core.hooksPath githooks`: a linked
    worktree runs its own checked-out hooks with its own root as the current directory, and the list is found
    only where leakscan looks at the main work tree (githooks/README.md §Limits)."""

    def setUp(self):
        super().setUp()
        self.env = clean_env()  # no LEAKSCAN_*: the hooks look for the list as they do in ~/.claude
        (self.repo / ".git" / "info" / "exclude").write_text("private/\n.env\n", encoding="utf-8")
        (self.repo / "private").mkdir()
        shutil.copy(str(self.denylist), str(self.repo / "private" / "denylist.tsv"))
        (self.repo / ".env").write_text(f"PROBE_VALUE={SECRET}\n", encoding="utf-8")
        hooks = self.repo / "githooks"
        hooks.mkdir()
        for name in ("pre-commit", "pre-merge-commit", "commit-msg", "leakscan.py"):
            shutil.copy2(str(HOOKS / name), str(hooks / name))
        self.git("add", "githooks")
        self.git("commit", "-q", "--no-verify", "-m", "hooks")
        self.git("config", "core.hooksPath", "githooks")
        self.linked = self.tmp / "linked"
        self.git("worktree", "add", "-q", str(self.linked), "-b", "feature")

    def stage_linked(self, rel, text):
        (self.linked / rel).write_text(text, encoding="utf-8")
        self.git("add", rel, cwd=self.linked)

    def test_clean_commit_passes(self):
        self.stage_linked("a.txt", "clean line\n")
        p = self.run_git("commit", "-q", "-m", "clean", cwd=self.linked)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertNotIn("skipped", p.stdout + p.stderr)

    def test_denylisted_line_is_refused_by_pre_commit(self):
        self.stage_linked("a.txt", "call acmecorp\n")
        p = self.run_git("commit", "-q", "-m", "probe", cwd=self.linked)
        self.assertRefused(p, NAME)
        self.assertIn("a.txt:1: employer → work-acme", p.stdout + p.stderr)

    def test_real_key_value_is_refused_by_pre_commit(self):
        self.stage_linked("v.txt", f"{SECRET}\n")
        p = self.run_git("commit", "-q", "-m", "probe", cwd=self.linked)
        self.assertRefused(p, SECRET)
        self.assertIn("v.txt:1: secret → PROBE_VALUE", p.stdout + p.stderr)

    def test_denylisted_message_is_refused_by_commit_msg(self):
        p = self.run_git("commit", "-q", "--allow-empty", "-m", "asked acmecorp", cwd=self.linked)
        self.assertRefused(p, NAME)
        self.assertIn("employer → work-acme", p.stdout + p.stderr)

    def test_denylisted_line_of_a_conflict_free_merge_is_refused_by_pre_merge_commit(self):
        self.git("checkout", "-q", "-b", "side")
        (self.repo / "in.txt").write_text("call acmecorp\n", encoding="utf-8")
        self.git("add", "in.txt")
        self.git("commit", "-q", "--no-verify", "-m", "incoming")
        self.git("checkout", "-q", "main")
        self.stage_linked("local.txt", "local\n")
        self.git("commit", "-q", "-m", "local", cwd=self.linked)
        head = self.git("rev-parse", "HEAD", cwd=self.linked)
        p = self.run_git("merge", "--no-edit", "side", cwd=self.linked)
        self.assertRefused(p, NAME)
        self.assertIn("in.txt:1: employer → work-acme", p.stdout + p.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.linked), head)

    def test_main_work_tree_without_a_denylist_refuses_the_commit_of_a_linked_one(self):
        (self.repo / "private" / "denylist.tsv").unlink()
        self.stage_linked("a.txt", "clean line\n")
        p = self.run_git("commit", "-q", "-m", "probe", cwd=self.linked)
        self.assertNotEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("linked worktree", p.stderr)
        self.assertIn("LEAKSCAN_DENYLIST", p.stderr)
        # the main work tree keeps the documented skip: a public clone has no list (githooks/README.md §CLI)
        self.stage("b.txt", "clean line\n")
        self.git("commit", "-q", "-m", "main")


class MissingGitleaksTest(HookCase):
    def test_commit_is_refused_without_gitleaks(self):
        self.stage("a.txt", "clean\n")
        p = self.run_git("commit", "-q", "-m", "probe", env=self.env_without_gitleaks())
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("gitleaks not installed: brew install gitleaks", p.stderr)


class MergeCase(HookCase):
    """A second clone commits with no hooks wired and this repository has moved on, so `git merge` of the
    clone's branch makes a merge commit without a conflict: git runs pre-merge-commit, not pre-commit."""

    def setUp(self):
        super().setUp()
        self.other = self.tmp / "other"
        self.git("clone", "-q", str(self.repo), str(self.other), cwd=self.tmp)
        self.git("remote", "add", "other", str(self.other))
        (self.repo / "local.txt").write_text("local\n", encoding="utf-8")
        self.git("add", "local.txt")
        self.git("commit", "-q", "--no-verify", "-m", "local")
        self.head = self.git("rev-parse", "HEAD")

    def incoming(self, rel, text):
        (self.other / rel).write_text(text, encoding="utf-8")
        self.git("add", rel, cwd=self.other)
        self.git("commit", "-q", "-m", "incoming", cwd=self.other)
        self.git("fetch", "-q", "other")

    def merge(self, env=None):
        return self.run_git("merge", "--no-edit", "other/main", env=env)

    def assertNotMerged(self):
        self.assertEqual(self.git("rev-parse", "HEAD"), self.head)


@unittest.skipUnless(GITLEAKS, "gitleaks not installed")
class MergeHooksTest(MergeCase):
    def test_clean_merge_passes(self):
        self.incoming("in.txt", "clean line\n")
        p = self.merge()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD^1"), self.head)
        self.assertEqual(self.git("rev-parse", "HEAD^2"), self.git("rev-parse", "other/main"))

    def test_denylisted_line_is_refused(self):
        self.incoming("in.txt", "call acmecorp\n")
        p = self.merge()
        self.assertRefused(p, NAME)
        self.assertIn("in.txt:1: employer → work-acme", p.stdout + p.stderr)
        self.assertNotMerged()
        # git leaves the refused merge in progress; the `git commit` that finishes it runs pre-commit.
        self.assertRefused(self.run_git("commit", "-q", "--no-edit"), NAME)
        self.assertNotMerged()

    def test_pull_of_a_diverged_branch_is_refused(self):
        (self.other / "in.txt").write_text("call acmecorp\n", encoding="utf-8")
        self.git("add", "in.txt", cwd=self.other)
        self.git("commit", "-q", "-m", "incoming", cwd=self.other)
        p = self.run_git("pull", "--no-rebase", "--no-edit", "other", "main")
        self.assertRefused(p, NAME)
        self.assertIn("in.txt:1: employer → work-acme", p.stdout + p.stderr)
        self.assertNotMerged()

    def test_denylisted_line_of_a_text_file_marked_not_diffable_is_refused(self):
        (self.other / ".gitattributes").write_text("*.svg -diff\n", encoding="utf-8")
        self.git("add", ".gitattributes", cwd=self.other)
        self.incoming("a.svg", f"<svg><!-- {NAME} --></svg>\n")
        p = self.merge()
        self.assertRefused(p, NAME)
        self.assertIn("a.svg:1: employer → work-acme", p.stdout + p.stderr)
        self.assertNotMerged()

    def test_real_key_value_is_refused(self):
        self.incoming("v.txt", f"{SECRET}\n")
        p = self.merge()
        self.assertRefused(p, SECRET)
        self.assertIn("v.txt:1: secret → PROBE_VALUE", p.stdout + p.stderr)
        self.assertNotMerged()

    def test_key_shape_is_refused_by_gitleaks(self):
        key = shaped_key()
        self.incoming("s.txt", f'aws_access_key_id = "{key}"\n')
        p = self.merge()
        self.assertRefused(p, key)
        self.assertNotIn("leakscan:", p.stdout + p.stderr)
        self.assertNotMerged()

    def test_without_denylist_only_secrets_are_checked(self):
        self.incoming("in.txt", f"call acmecorp\n{SECRET}\n")
        env = clean_env(LEAKSCAN_DENYLIST=str(self.tmp / "absent.tsv"), LEAKSCAN_SECRETS=str(self.secrets))
        p = self.merge(env)
        self.assertRefused(p, SECRET)
        self.assertIn("in.txt:2: secret → PROBE_VALUE", p.stdout + p.stderr)
        self.assertNotIn("employer", p.stdout + p.stderr)


class MergeWithoutGitleaksTest(MergeCase):
    def test_merge_is_refused_without_gitleaks(self):
        # commit-msg runs for a merge as well and refuses the same way, so it is left out here.
        hooks = self.tmp / "hooks"
        hooks.mkdir()
        for name in ("pre-commit", "pre-merge-commit", "leakscan.py"):
            shutil.copy2(str(HOOKS / name), str(hooks / name))
        self.git("config", "core.hooksPath", str(hooks))
        self.incoming("in.txt", "clean line\n")
        p = self.merge(self.env_without_gitleaks())
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("gitleaks not installed: brew install gitleaks", p.stderr)
        self.assertNotMerged()


class FastForwardTest(HookCase):
    """githooks/README.md §Limits: a fast-forward makes no commit, so no hook sees what it brings."""

    def test_fast_forward_runs_no_hook(self):
        self.git("checkout", "-q", "-b", "ahead")
        self.stage("in.txt", f"call {NAME}\n")
        self.git("commit", "-q", "--no-verify", "-m", "ahead")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--ff-only", "ahead")
        self.assertIn(NAME, self.git("show", "HEAD:in.txt"))
        self.assertHooksWired()


class PrePushTest(HookCase):
    def setUp(self):
        super().setUp()
        self.remote = self.tmp / "remote.git"
        self.git("init", "-q", "--bare", str(self.remote), cwd=self.tmp)
        self.git("remote", "add", "origin", str(self.remote))

    def test_first_push_of_a_root_needs_allow_root(self):
        root = self.git("rev-parse", "HEAD")
        self.assertNotEqual(self.run_git("push", "-q", "origin", "main").returncode, 0)
        self.git("push", "-q", "origin", "main", env=dict(self.env, LEAKSCAN_ALLOW_ROOT=root))

    def test_second_root_is_refused_and_normal_push_passes(self):
        self.git("push", "-q", "origin", "main", env=dict(self.env, LEAKSCAN_ALLOW_ROOT=self.git("rev-parse", "HEAD")))
        self.git("checkout", "-q", "--orphan", "x")
        self.git("commit", "-q", "--allow-empty", "--no-verify", "-m", "second root")
        p = self.run_git("push", "-q", "origin", "x")
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("root → refs/heads/x", p.stdout + p.stderr)
        self.git("checkout", "-q", "main")
        self.git("commit", "-q", "--allow-empty", "--no-verify", "-m", "next")
        self.git("push", "-q", "origin", "main")

    def test_allow_root_that_names_no_commit_stops_the_push_naming_the_variable(self):
        p = self.run_git("push", "-q", "origin", "main", env=dict(self.env, LEAKSCAN_ALLOW_ROOT="not-a-commit"))
        self.assertNotEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("leakscan: LEAKSCAN_ALLOW_ROOT does not name a commit", p.stderr)
        self.assertEqual(self.git("ls-remote", "origin"), "")

    def test_archive_remote_takes_any_history(self):
        archive = self.tmp / "archive.git"
        self.git("init", "-q", "--bare", str(archive), cwd=self.tmp)
        self.git("remote", "add", "archive", str(archive))
        self.git("push", "-q", "archive", "main")

    def publish_root_and_make_a_second_one(self):
        self.git("push", "-q", "origin", "main", env=dict(self.env, LEAKSCAN_ALLOW_ROOT=self.git("rev-parse", "HEAD")))
        self.git("checkout", "-q", "--orphan", "x")
        self.git("commit", "-q", "--allow-empty", "--no-verify", "-m", "second root")
        root = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "main")
        return root

    # git passes a push source as typed, spaces included: the hook line then has more than four fields.
    def test_source_expression_with_spaces_is_refused(self):
        self.publish_root_and_make_a_second_one()
        p = self.run_git("push", "-q", "origin", "x^{/second root}:refs/heads/z")
        self.assertNotEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.git("ls-remote", "origin", "refs/heads/z"), "")

    def test_lightweight_tag_on_a_second_root_is_refused(self):
        root = self.publish_root_and_make_a_second_one()
        self.git("tag", "light", root)
        p = self.run_git("push", "-q", "origin", "light")
        self.assertNotEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.git("ls-remote", "origin", "refs/tags/light"), "")

    def test_annotated_tag_on_a_second_root_is_refused(self):
        root = self.publish_root_and_make_a_second_one()
        self.git("tag", "-a", "-m", "annotated", "noted", root)
        p = self.run_git("push", "-q", "origin", "noted")
        self.assertNotEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.git("ls-remote", "origin", "refs/tags/noted"), "")

    # A clone whose `origin` once led to the old history keeps `refs/remotes/origin/*` after `set-url` or a
    # fetch without --prune; the remote that receives the push does not store that history.
    def test_stale_remote_tracking_ref_does_not_let_a_second_root_through(self):
        root = self.publish_root_and_make_a_second_one()
        self.git("update-ref", "refs/remotes/origin/old", root)
        self.git("tag", "light", root)
        self.assertNotEqual(self.run_git("push", "-q", "origin", "light").returncode, 0)
        self.assertNotEqual(self.run_git("push", "-q", "origin", f"{root}:refs/heads/x").returncode, 0)
        self.assertEqual(self.git("ls-remote", "origin", "refs/tags/light", "refs/heads/x"), "")

    def test_url_credentials_of_a_refused_push_are_not_printed(self):
        root = self.publish_root_and_make_a_second_one()
        typed = "https://u:syntheticTok0042probe@example.org/r.git"
        self.git("config", f"url.{self.remote}.insteadOf", typed)
        self.git("tag", "light", root)
        p = self.run_git("push", "-q", typed, "light")
        self.assertNotEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("root → refs/tags/light", p.stdout + p.stderr)
        self.assertIn("another history to https://example.org/r.git", p.stdout + p.stderr)
        self.assertNotIn("syntheticTok0042probe", p.stdout + p.stderr)

    def test_the_push_url_is_listed_not_the_fetch_url(self):
        # `remote.<name>.pushurl` sends the push elsewhere than `remote.<name>.url`; git hands the hook the former
        root = self.publish_root_and_make_a_second_one()
        self.git("push", "-q", "--no-verify", "origin", "x")  # the fetch URL stores the second root
        elsewhere = self.tmp / "elsewhere.git"
        self.git("init", "-q", "--bare", str(elsewhere), cwd=self.tmp)
        self.git("config", "remote.origin.pushurl", str(elsewhere))
        self.git("tag", "light", root)
        self.assertNotEqual(self.run_git("push", "-q", "origin", "light").returncode, 0)
        self.assertEqual(self.git("ls-remote", str(elsewhere)), "")

    def test_publication_order_stays_pushable(self):
        """Publication order (ADR-064, githooks/README.md §Matching rules): the cleanup goes to the archive, the
        new root goes by URL with LEAKSCAN_ALLOW_ROOT, then `origin` is renamed to `archive` and a new `origin`
        takes ordinary pushes."""
        old_root = self.git("rev-parse", "HEAD")
        # `origin` is the private archive and already stores the old history (a clone of it does)
        self.git("push", "-q", "--no-verify", "origin", "main")
        self.git("commit", "-q", "--allow-empty", "--no-verify", "-m", "cleanup")
        self.git("tag", "old", old_root)
        self.git("push", "-q", "origin", "main")  # the cleanup reaches the archive
        # the new root goes by URL with the variable, nothing else does
        public = self.tmp / "public.git"
        self.git("init", "-q", "--bare", str(public), cwd=self.tmp)
        root = self.git("commit-tree", "HEAD^{tree}", "-m", "publish")
        refused = self.run_git("push", "-q", str(public), f"{root}:refs/heads/main")
        self.assertNotEqual(refused.returncode, 0, refused.stdout + refused.stderr)
        self.git("push", "-q", str(public), f"{root}:refs/heads/main", env=dict(self.env, LEAKSCAN_ALLOW_ROOT=root))
        # the archive keeps the old name, the public repository becomes `origin`
        self.git("remote", "rename", "origin", "archive")
        self.git("remote", "add", "origin", str(public))
        self.git("fetch", "-q", "origin")
        self.git("reset", "-q", "--soft", root)
        self.git("commit", "-q", "--allow-empty", "--no-verify", "-m", "next")
        self.git("push", "-q", "origin", "main")
        self.assertNotEqual(self.run_git("push", "-q", "origin", "old").returncode, 0)
        self.git("push", "-q", "archive", "old")


class ArchiveTransferTest(HookCase):
    """githooks/README.md §Limits: the content hooks run for `git commit` and a conflict-free `git merge` only,
    so a commit taken from the archive history crosses by `git checkout archive/<ref> -- <path>` and
    `git commit`, never by cherry-pick."""

    def archive_commit(self):
        self.git("checkout", "-q", "-b", "old")
        (self.repo / "old.txt").write_text(f"call {NAME}\n", encoding="utf-8")
        self.git("add", "old.txt")
        self.git("commit", "-q", "--no-verify", "-m", "old work")
        self.git("checkout", "-q", "main")

    def test_cherry_pick_runs_no_commit_hook(self):
        self.archive_commit()
        self.git("cherry-pick", "old")
        self.assertIn(NAME, self.git("show", "HEAD:old.txt"))
        self.assertHooksWired()

    # The other commands CLAUDE.md names as making commits no content hook sees (HooksDocTest reads the sentence).
    def test_revert_runs_no_commit_hook(self):
        self.stage("old.txt", f"call {NAME}\n")
        self.git("commit", "-q", "--no-verify", "-m", "old work")
        self.git("rm", "-q", "old.txt")
        self.git("commit", "-q", "--no-verify", "-m", "drop it")
        self.git("revert", "--no-edit", "HEAD")
        self.assertIn(NAME, self.git("show", "HEAD:old.txt"))
        self.assertHooksWired()

    def test_rebase_runs_no_commit_hook(self):
        self.archive_commit()
        self.stage("ahead.txt", "clean\n")
        self.git("commit", "-q", "--no-verify", "-m", "ahead")
        self.git("rebase", "main", "old")
        self.assertIn(NAME, self.git("show", "old:old.txt"))
        self.assertEqual(self.git("rev-parse", "old^"), self.git("rev-parse", "main"))
        self.assertHooksWired()

    def test_am_runs_no_commit_hook(self):
        self.archive_commit()
        patch = self.tmp / "old.patch"
        patch.write_text(self.run_git("format-patch", "-1", "--stdout", "old").stdout, encoding="utf-8")
        self.git("am", str(patch))
        self.assertIn(NAME, self.git("show", "HEAD:old.txt"))
        self.assertHooksWired()

    def test_commit_tree_runs_no_hook(self):
        self.archive_commit()
        commit = self.git("commit-tree", "old^{tree}", "-p", "HEAD", "-m", "carried over")
        self.assertIn(NAME, self.git("show", f"{commit}:old.txt"))
        self.assertHooksWired()

    @unittest.skipUnless(GITLEAKS, "gitleaks not installed")
    def test_checkout_of_a_path_then_commit_is_refused(self):
        self.archive_commit()
        self.git("checkout", "old", "--", "old.txt")
        p = self.run_git("commit", "-q", "-m", "carry old.txt over")
        self.assertRefused(p, NAME)
        self.assertIn("old.txt:1: employer → work-acme", p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
