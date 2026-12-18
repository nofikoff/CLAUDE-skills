"""Tests for revision.py — run: cd ~/.claude/skills/speckit-revision/tests && python3 -I -m unittest -v"""
import datetime
import importlib.util
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "revision.py"

spec = importlib.util.spec_from_file_location("revision", SCRIPT)
rv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rv)

# /usr/bin/python3 on macOS is 3.9; Affects matching goes through PurePath.full_match (adr_affects.py).
needs_full_match = unittest.skipUnless(sys.version_info >= (3, 13),
                                       "Affects matching needs PurePath.full_match, Python 3.13+")
TODAY = "2026-11-08"
SHA = "0" * 40
LEDGER_HEAD = ("# Retired packages\n\n| Num | Slug | Event | Sha | Release | MR | Note |\n"
               "|-----|------|-------|-----|---------|----|------|\n")


def run_scan(*args, cwd=None, env=None):
    full_env = dict(os.environ, **(env or {}))
    # The session pin would outrank nothing here (--package is explicit), but keep the probes hermetic.
    full_env.pop("SPECIFY_FEATURE_DIRECTORY", None)
    return subprocess.run([sys.executable, "-I", str(SCRIPT), *args], cwd=cwd,
                          capture_output=True, text=True, env=full_env)


class Repo:
    """A throwaway git repository with specs/, specs/RETIRED.md and docs/techdebt/.

    Commits take an author address and a date, so the own-repo rule (authors over 30 days) and the
    age of a debt can be set up exactly.
    """

    def __init__(self, email="me@example.com"):
        self.path = Path(tempfile.mkdtemp())
        self.env = {"GIT_CEILING_DIRECTORIES": str(self.path.parent)}
        self.git("init", "-q")
        if email is not None:
            self.git("config", "user.email", email)
        self.git("config", "user.name", "Me")
        self.git("config", "commit.gpgsign", "false")

    def close(self):
        shutil.rmtree(self.path)

    def git(self, *args, env=None):
        full_env = dict(os.environ, **self.env, **(env or {}))
        return subprocess.run(["git", *args], cwd=self.path, capture_output=True, text=True,
                              check=True, env=full_env).stdout

    def write(self, rel, text):
        p = self.path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def commit(self, message="c", author=None, when=None):
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message, env=commit_env(author, when))

    def package(self, key, *, created="2026-11-01", tasks=None, header=""):
        self.write(f"specs/{key}/spec.md",
                   f"# Feature Specification: {key}\n\n**Created**: {created}\n\n**Status**: Draft\n{header}\n"
                   "## Clarifications\n\n- Q: x → A: y\n\n## User Scenarios & Testing\n")
        if tasks is not None:
            self.write(f"specs/{key}/tasks.md", tasks)

    def ledger(self, *events):
        """(NNN-slug, event) rows in specs/RETIRED.md; retired and abandoned carry a full sha, as ledger.sh demands."""
        rows = []
        for key, event in events:
            num, slug = key.split("-", 1)
            sha = SHA if event in ("retired", "abandoned") else "-"
            rows.append(f"| {num} | {slug} | {event} | {sha} | - | - | note |\n")
        self.write("specs/RETIRED.md", LEDGER_HEAD + "".join(rows))

    def debt(self, name, *, next_actor="us", filed="2026-11-01", closes=None, affects=None, postponed=None,
             extra=""):
        self.write(f"docs/techdebt/{name}.md", f"# Debt {name}\n\n{debt_header(next_actor, filed, closes, affects, postponed)}"
                                               f"{extra}\n## Context\n\nWhy.\n")

    def scan(self, *args, today=TODAY):
        r = run_scan("scan", "--repo", str(self.path), "--json", "--today", today, *args, env=self.env)
        if r.returncode != 0:
            raise AssertionError(f"scan exited {r.returncode}: {r.stderr}")
        return json.loads(r.stdout)


def commit_env(author=None, when=None):
    env = {}
    if author:
        name = author.split("@")[0]
        env.update(GIT_AUTHOR_EMAIL=author, GIT_AUTHOR_NAME=name, GIT_COMMITTER_EMAIL=author, GIT_COMMITTER_NAME=name)
    if when:
        env.update(GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
    return env


def debt_header(next_actor="us", filed="2026-11-01", closes=None, affects=None, postponed=None):
    lines = [f"- **Next actor:** {next_actor}"]
    if closes is not None:
        lines.append(f"- **Closes when:** {closes}")
    if affects is not None:
        lines.append(f"- **Affects:** {affects}")
    if postponed is not None:
        lines.append(f"- **Postponed until:** {postponed}")
    if filed is not None:
        lines.append(f"- **Filed:** {filed}")
    lines.append("- **Source:** review")
    return "\n".join(lines) + "\n"


class ExitCodeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        # git must not walk up into a repository that happens to contain the temp directory.
        self.env = {"GIT_CEILING_DIRECTORIES": str(self.tmp.parent)}

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def git_repo(self):
        subprocess.run(["git", "init", "-q", str(self.tmp)], check=True)
        return self.tmp

    def test_outside_a_git_repository_exits_3(self):
        r = run_scan("scan", "--repo", str(self.tmp), env=self.env)
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertIn("git", r.stderr)

    def test_unknown_argument_exits_2(self):
        r = run_scan("scan", "--repo", str(self.git_repo()), "--no-such-flag", env=self.env)
        self.assertEqual(r.returncode, 2, r.stderr)

    def test_missing_subcommand_exits_2(self):
        self.assertEqual(run_scan(env=self.env).returncode, 2)

    def test_malformed_today_exits_2(self):
        r = run_scan("scan", "--repo", str(self.git_repo()), "--today", "08.11.2026", env=self.env)
        self.assertEqual(r.returncode, 2)
        self.assertIn("--today", r.stderr)

    def test_repo_that_is_not_a_directory_exits_2(self):
        r = run_scan("scan", "--repo", str(self.tmp / "missing"), env=self.env)
        self.assertEqual(r.returncode, 2)

    def test_empty_repository_scans_to_an_empty_list(self):
        repo = self.git_repo()
        r = run_scan("scan", "--repo", str(repo), "--json", "--today", TODAY, env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual(Path(out["repo"]).resolve(), repo.resolve())
        self.assertEqual((out["rows"], out["hidden"]), ([], []))


@unittest.skipIf(os.geteuid() == 0, "root reads a file whatever its mode")
class UnreadableInputTest(unittest.TestCase):
    """An input the scan cannot read is exit 2 with its path, never a traceback."""

    def setUp(self):
        self.repo = Repo()
        self.locked = None

    def tearDown(self):
        if self.locked:
            self.locked.chmod(0o700)
        self.repo.close()

    def assert_exit_2_naming(self, path):
        self.locked = path
        path.chmod(0)
        r = run_scan("scan", "--repo", str(self.repo.path), "--json", "--today", TODAY, env=self.repo.env)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn(path.name, r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)

    def test_an_unreadable_debt_file(self):
        self.repo.debt("2026-11-01-locked", closes="decision: us")
        self.assert_exit_2_naming(self.repo.path / "docs/techdebt/2026-11-01-locked.md")

    def test_an_unreadable_debt_directory(self):
        self.repo.debt("2026-11-01-x", closes="decision: us")
        self.assert_exit_2_naming(self.repo.path / "docs/techdebt")

    def test_an_unreadable_spec_read_in_a_probe_thread(self):
        self.repo.package("004-locked", tasks=SESSION_MAP_DONE)
        self.assert_exit_2_naming(self.repo.path / "specs/004-locked/spec.md")


class DebtHeaderTest(unittest.TestCase):
    """The header of a per-item entry and of each open living-log item."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.root)

    def entries(self, name, text):
        rel = f"docs/techdebt/{name}"
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return rv.debt_entries(str(self.root), rel)

    def one(self, header):
        (debt,) = self.entries("2026-11-01-x.md", f"# X\n\n{header}\n## Context\n\n- **Closes when:** prose\n")
        return debt

    def test_fields_of_the_header(self):
        debt = self.one(debt_header(next_actor="business", filed="2026-09-15", affects="skills/seo/** · hooks/x.py"))
        self.assertEqual(debt.next_actor, "business")
        self.assertEqual(debt.filed, datetime.date(2026, 9, 15))
        self.assertEqual(debt.affects, ["skills/seo/**", "hooks/x.py"])
        self.assertEqual(debt.ref, "docs/techdebt/2026-11-01-x.md")
        self.assertIsNone(debt.closes, "a label below the first `## ` is prose, not the header")

    def test_a_broken_closes_when_reaches_the_entry_with_its_file_line(self):
        # The grammar itself is tested in docs-for-agents/tests/test_techdebt_header.py.
        debt = self.one(debt_header(closes="decision: business") + "- **Closes when:** decision: us\n")
        self.assertIsNone(debt.closes)
        self.assertEqual([(e["field"], e["line"]) for e in debt.errors], [("Closes when", 7)])

    def test_affects_grammar_error_comes_from_adr_affects(self):
        debt = self.one(debt_header(affects="/abs/**"))
        self.assertEqual([(e["field"], e["line"]) for e in debt.errors], [("Affects", 4)])
        self.assertIn("starts with `/`", debt.errors[0]["message"])

    def test_affects_none_is_an_empty_list(self):
        debt = self.one(debt_header(affects="none"))
        self.assertEqual((debt.affects, debt.errors), ([], []))

    def test_postponed_until_in_the_debt_form(self):
        debt = self.one(debt_header(postponed="2026-12-04 — ждём замер"))
        self.assertEqual((debt.postponed.until, debt.postponed.reason), (datetime.date(2026, 12, 4), "ждём замер"))

    def test_postponed_until_in_the_package_form(self):
        lines = ["# Feature Specification: X", "", "**Status**: Draft", "", "**Postponed until**: 2026-12-04 — релиз"]
        postponed, errors = rv.parse_postponed(lines, 1)
        self.assertEqual((postponed.until, postponed.reason, errors), (datetime.date(2026, 12, 4), "релиз", []))

    def test_malformed_postponed_until_is_an_error_and_hides_nothing(self):
        debt = self.one(debt_header(postponed="скоро"))
        self.assertIsNone(debt.postponed)
        self.assertEqual([e["field"] for e in debt.errors], ["Postponed until"])

    def test_living_log_items_under_open_only(self):
        text = ("# Landing log\n\n## Open\n\n### First item\n\n" + debt_header(closes="decision: us") +
                "\nBody of the first.\n\n### Second item\n\n" + debt_header(next_actor="none") +
                "\n## Closed\n\n### Closed item\n\n- **Closes when:** broken\n")
        items = self.entries("2026-10-12-landing.md", text)
        self.assertEqual([d.ref for d in items], ["docs/techdebt/2026-10-12-landing.md#first-item",
                                                   "docs/techdebt/2026-10-12-landing.md#second-item"])
        self.assertEqual(items[0].closes.kind, "decision")
        self.assertEqual(items[1].next_actor, "none")
        self.assertTrue(all(not d.errors for d in items), "the closed item's broken line is not read")

    def test_a_section_that_only_starts_with_open_does_not_make_a_living_log(self):
        text = "# X\n\n" + debt_header(closes="decision: us") + "\n## Open questions\n\n### Which one\n\nBody.\n"
        (debt,) = self.entries("2026-11-01-x.md", text)
        self.assertEqual((debt.ref, debt.closes.kind), ("docs/techdebt/2026-11-01-x.md", "decision"))

    def test_living_log_line_numbers_are_file_lines(self):
        text = "# Log\n\n## Open\n\n### Item\n\n- **Affects:** /abs/**\n"
        (item,) = self.entries("2026-10-12-log.md", text)
        self.assertEqual(item.errors[0]["line"], 7)


SESSION_MAP_DONE = "## Phase 1\n\n- [ ] T001 a\n\n## Session Map\n\n- [x] S1 Steps 1.1\n"
TICKED_HALF = "## Phase 1\n\n- [x] T001 a\n- [ ] T002 b\n"
TICKED_NONE = "## Phase 1\n\n- [ ] T001 a\n"
# A command that exits 1 without touching the tree: the condition is not met, and no row comes of it.
NOT_YET = "event: not yet — `false`"


def by_ref(result):
    return {r["ref"]: r for r in result["rows"]}


class RowsTest(unittest.TestCase):
    """Which packages and debts reach the table, and which go to `hidden`."""

    @classmethod
    def setUpClass(cls):
        r = cls.repo = Repo()
        r.package("003-dissolved", tasks=SESSION_MAP_DONE)
        r.package("004-done", tasks=SESSION_MAP_DONE)
        r.package("005-midway", tasks=TICKED_HALF)
        r.package("006-unticked", tasks=TICKED_NONE)
        r.package("007-docsonly", tasks=TICKED_NONE)
        r.package("008-notasks")
        r.package("009-later", tasks=SESSION_MAP_DONE, header="\n**Postponed until**: 2026-12-01 — после релиза\n")
        r.package("010-was-later", tasks=SESSION_MAP_DONE, header="\n**Postponed until**: 2026-11-01 — прошло\n")
        r.ledger(("003-dissolved", "dissolved"))
        r.debt("2026-09-01-old-ours", filed="2026-09-01", closes="decision: business")
        r.debt("2026-10-09-thirty-days", filed="2026-10-09", closes=NOT_YET)
        r.debt("2026-11-01-no-condition", next_actor="none")
        r.debt("2026-11-02-quiet", closes=NOT_YET)
        r.debt("2026-11-03-later", postponed="2026-12-01 — ждём замер")
        r.debt("2026-11-04-was-later", postponed="2026-11-01 — прошло")
        r.write("docs/techdebt/2026-10-12-log.md",
                "# Log\n\n## Open\n\n### Postponed item\n\n" + debt_header(postponed="2026-12-01 — позже") +
                "\n### Open item\n\n" + debt_header(next_actor="none") +
                "\n## Closed\n\n### Closed item\n\n" + debt_header(next_actor="none"))
        r.write("docs/techdebt/README.md", "# Index\n")
        r.write("src/app.py", "x\n")
        r.commit("init")
        # Code commits carrying the trailer: in-branch PASS for 005 and 006, nothing for 007.
        for num in ("005", "006"):
            r.write("src/app.py", f"{num}\n")
            r.git("add", "src/app.py")
            r.git("commit", "-q", "-m", f"feat: {num}", "-m", f"Spec: {num}")
        cls.result = r.scan()
        cls.rows = by_ref(cls.result)
        cls.hidden = {h["ref"]: h["why"] for h in cls.result["hidden"]}

    @classmethod
    def tearDownClass(cls):
        cls.repo.close()

    def test_dissolved_package_is_not_shown(self):
        self.assertNotIn("specs/003-dissolved", self.rows)
        self.assertNotIn("specs/003-dissolved", self.hidden)

    def test_implement_ok_is_ready_to_dissolve(self):
        row = self.rows["specs/004-done"]
        self.assertEqual((row["kind"], row["reason"]), ("package", "ready-to-dissolve"))
        self.assertIn("gate:implement status:OK", row["detail"])

    def test_implement_open_is_not_shown_even_with_in_branch_pass(self):
        self.assertNotIn("specs/005-midway", self.rows)

    def test_implement_unknown_is_decided_by_in_branch(self):
        row = self.rows["specs/006-unticked"]
        self.assertEqual(row["reason"], "ready-to-dissolve")
        self.assertIn("gate:in-branch status:PASS", row["detail"])
        self.assertNotIn("specs/007-docsonly", self.rows, "in-branch ASK is not PASS")

    def test_in_branch_is_asked_alone_of_the_retire_gates(self):
        with mock.patch.object(rv, "run_script", wraps=rv.run_script) as ran:
            rv.scan(str(self.repo.path), [], datetime.date(2026, 11, 8))
        retire = [call.args[1] for call in ran.call_args_list if call.args[0] == rv.RETIRE_GATES_SH]
        self.assertTrue(retire)
        for args in retire:
            self.assertEqual(args[2:], ["--only", "in-branch"])

    def test_package_without_tasks_is_not_shown(self):
        self.assertNotIn("specs/008-notasks", self.rows)

    def test_postponed_until_in_the_future_hides_package_debt_and_log_item(self):
        self.assertEqual(self.hidden, {
            "specs/009-later": "postponed until 2026-12-01 — после релиза",
            "docs/techdebt/2026-11-03-later.md": "postponed until 2026-12-01 — ждём замер",
            "docs/techdebt/2026-10-12-log.md#postponed-item": "postponed until 2026-12-01 — позже",
        })
        for ref in self.hidden:
            self.assertNotIn(ref, self.rows)

    def test_postponed_until_in_the_past_hides_nothing(self):
        self.assertEqual(self.rows["specs/010-was-later"]["reason"], "ready-to-dissolve")
        self.assertEqual(self.rows["docs/techdebt/2026-11-04-was-later.md"]["reason"], "no-closes-when")

    def test_our_debt_older_than_30_days_is_stale(self):
        row = self.rows["docs/techdebt/2026-09-01-old-ours.md"]
        self.assertEqual((row["kind"], row["reason"]), ("debt", "stale-us"))
        self.assertIn("68", row["detail"])
        self.assertNotIn("docs/techdebt/2026-10-09-thirty-days.md", self.rows, "30 days is not older than 30")

    def test_debt_without_closes_when(self):
        self.assertEqual(self.rows["docs/techdebt/2026-11-01-no-condition.md"]["reason"], "no-closes-when")
        self.assertNotIn("docs/techdebt/2026-11-02-quiet.md", self.rows)

    def test_living_log_items(self):
        self.assertEqual(self.rows["docs/techdebt/2026-10-12-log.md#open-item"]["reason"], "no-closes-when")
        self.assertFalse([ref for ref in self.rows if "closed-item" in ref], "an item under ## Closed is out of the revision")
        self.assertNotIn("docs/techdebt/README.md", self.rows)

    def test_rows_are_grouped_by_reason(self):
        reasons = [r["reason"] for r in self.result["rows"]]
        self.assertEqual(reasons, sorted(reasons, key=rv.REASONS.index))


class AffectsRowsTest(unittest.TestCase):
    """`Affects` against `--area` and against the files of the tree."""

    @classmethod
    def setUpClass(cls):
        r = cls.repo = Repo()
        r.write("src/billing/total.py", "t\n")
        r.write("src/auth/login.py", "l\n")
        r.debt("2026-11-01-billing", closes=NOT_YET, affects="src/billing/**")
        r.debt("2026-11-01-auth", closes=NOT_YET, affects="src/auth/login.py")
        r.debt("2026-11-01-gone", closes=NOT_YET, affects="src/gone/** · lib/old.py")
        r.debt("2026-11-01-pathless", closes=NOT_YET, affects="none")
        r.debt("2026-11-01-broken", closes=NOT_YET, affects="/abs/**")
        r.debt("2026-11-01-mixed", closes=NOT_YET, affects="none · src/billing/**")
        # A file named `none` must not make the `none` of the mixed entry match as a glob.
        r.write("none", "n\n")
        r.commit("init")

    @classmethod
    def tearDownClass(cls):
        cls.repo.close()

    def scan_in_process(self, *area):
        return rv.scan(str(self.repo.path), list(area), datetime.date(2026, 11, 8))

    @needs_full_match
    def test_overlap_with_the_area(self):
        rows = by_ref(self.repo.scan("--area", "src/billing/**"))
        row = rows["docs/techdebt/2026-11-01-billing.md"]
        self.assertEqual(row["reason"], "affects-overlap")
        self.assertIn("src/billing/**", row["detail"])
        self.assertNotIn("docs/techdebt/2026-11-01-auth.md", rows)

    @needs_full_match
    def test_area_not_in_the_tree_yet_overlaps_by_its_fixed_prefix(self):
        rows = by_ref(self.repo.scan("--area", "src/billing/export/**"))
        self.assertEqual(rows["docs/techdebt/2026-11-01-billing.md"]["reason"], "affects-overlap")

    @needs_full_match
    def test_affects_matching_no_file_is_stale(self):
        row = by_ref(self.repo.scan())["docs/techdebt/2026-11-01-gone.md"]
        self.assertEqual(row["reason"], "affects-stale")
        self.assertIn("src/gone/**", row["detail"])

    @needs_full_match
    def test_affects_none_gives_neither_row(self):
        rows = by_ref(self.repo.scan("--area", "**"))
        self.assertNotIn("docs/techdebt/2026-11-01-pathless.md", rows)

    @needs_full_match
    def test_area_takes_several_globs(self):
        rows = by_ref(self.repo.scan("--area", "src/billing/**", "src/auth/*.py"))
        for name, glob in (("billing", "src/billing/**"), ("auth", "src/auth/login.py")):
            with self.subTest(name):
                row = rows[f"docs/techdebt/2026-11-01-{name}.md"]
                self.assertEqual(row["reason"], "affects-overlap")
                self.assertIn(glob, row["detail"])

    @needs_full_match
    def test_none_next_to_a_glob_is_a_grammar_error_and_never_a_glob(self):
        row = by_ref(self.repo.scan("--area", "none"))["docs/techdebt/2026-11-01-mixed.md"]
        self.assertEqual(row["reason"], "affects-stale")
        self.assertIn("`none` stands alone", row["detail"])
        self.assertNotIn("Affects в области фичи", row["detail"])

    @needs_full_match
    def test_grammar_error_shows_in_the_row(self):
        row = by_ref(self.repo.scan())["docs/techdebt/2026-11-01-broken.md"]
        self.assertEqual(row["reason"], "affects-stale")
        self.assertIn("starts with `/`", row["detail"])

    @needs_full_match
    def test_no_area_builds_no_overlap_and_says_so(self):
        result = self.repo.scan()
        self.assertNotIn("affects-overlap", {r["reason"] for r in result["rows"]})
        self.assertTrue([s for s in result["skipped"] if "--area" in s], result["skipped"])

    def test_below_python_3_13_neither_affects_row_and_one_reason(self):
        if sys.version_info >= (3, 13):
            with mock.patch.object(rv.sys, "version_info", (3, 12, 0, "final", 0)):
                result = self.scan_in_process("src/billing/**")
        else:
            result = self.scan_in_process("src/billing/**")
        self.assertFalse({"affects-overlap", "affects-stale"} & {r["reason"] for r in result["rows"]})
        about_affects = [s for s in result["skipped"] if "Affects" in s or "--area" in s]
        self.assertEqual(about_affects, ["сравнение Affects пропущено: Python < 3.13"])


class BrokenFieldsTest(unittest.TestCase):
    """A header field that does not parse switches off what reads it; the scan says which field and where."""

    @classmethod
    def setUpClass(cls):
        r = cls.repo = Repo()
        r.debt("2026-11-01-bad-filed", filed="вчера", closes="decision: us")
        r.debt("2026-11-01-bad-postponed", postponed="2026-12-01 - ждём замер", closes="decision: us")
        r.package("004-bad-postponed", tasks=SESSION_MAP_DONE, header="\n**Postponed until**: 2026-12-01 - после релиза\n")
        r.write("docs/techdebt/2026-10-12-log.md", "# Log\n\n## Open\n\n### Item\n\n" +
                debt_header(filed="2026-13-45", closes="decision: us"))
        r.commit("init")
        cls.result = r.scan()
        cls.skipped = cls.result["skipped"]

    @classmethod
    def tearDownClass(cls):
        cls.repo.close()

    def test_a_filed_that_is_not_a_date_is_named_and_the_debt_is_not_called_stale(self):
        self.assertIn("docs/techdebt/2026-11-01-bad-filed.md: строка 5: Filed ждёт YYYY-MM-DD, получено 'вчера'", self.skipped)
        self.assertNotIn("stale-us", {r["reason"] for r in self.result["rows"]})

    def test_a_postponement_with_a_hyphen_is_named_for_a_debt_and_it_hides_nothing(self):
        note = "docs/techdebt/2026-11-01-bad-postponed.md: строка 5: Postponed until ждёт `YYYY-MM-DD — <причина>`"
        self.assertTrue([s for s in self.skipped if s.startswith(note)], self.skipped)
        self.assertIn("docs/techdebt/2026-11-01-bad-postponed.md", by_ref(self.result))

    def test_a_postponement_with_a_hyphen_is_named_for_a_package_and_it_hides_nothing(self):
        note = "specs/004-bad-postponed/spec.md: строка 7: Postponed until ждёт `YYYY-MM-DD — <причина>`"
        self.assertTrue([s for s in self.skipped if s.startswith(note)], self.skipped)
        self.assertIn("specs/004-bad-postponed", by_ref(self.result))

    def test_a_living_log_item_is_named_by_its_ref(self):
        self.assertIn("docs/techdebt/2026-10-12-log.md#item: строка 9: Filed ждёт YYYY-MM-DD, получено '2026-13-45'", self.skipped)

    def test_the_fields_a_row_already_carries_are_not_repeated(self):
        # `Closes when` and `Affects` errors reach the row detail; a second copy would be noise.
        repo = Repo()
        try:
            repo.debt("2026-11-01-x", closes="when: someday", affects="/abs/**")
            repo.commit("init")
            self.assertEqual([s for s in repo.scan()["skipped"] if s.startswith("docs/techdebt/2026-11-01-x.md")], [])
        finally:
            repo.close()


class OutputTest(unittest.TestCase):
    """The JSON keys and the Markdown table for the author."""

    @classmethod
    def setUpClass(cls):
        r = cls.repo = Repo()
        r.package("004-done", tasks=SESSION_MAP_DONE)
        r.debt("2026-09-01-a-debt-with-a-really-long-file-name-for-the-table", filed="2026-09-01",
               closes="decision: business")
        r.debt("2026-11-01-no-condition", next_actor="none")
        r.commit("init")

    @classmethod
    def tearDownClass(cls):
        cls.repo.close()

    def markdown(self):
        r = run_scan("scan", "--repo", str(self.repo.path), "--today", TODAY, env=self.repo.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_json_keys(self):
        result = self.repo.scan()
        self.assertEqual(set(result), {"repo", "own_repo", "authors_30d", "rows", "hidden", "skipped"})
        self.assertEqual(set(result["rows"][0]), {"kind", "ref", "reason", "detail"})

    def test_markdown_table_rows_fit_100_characters(self):
        out = self.markdown()
        table = [line for line in out.splitlines() if line.startswith("|")]
        self.assertEqual(table[0], "| # | Что | Почему | Факт |")
        self.assertEqual(len(table), 2 + 3)
        for line in table:
            self.assertLessEqual(len(line), 100, line)

    def test_clipped_cells_are_given_in_full_under_the_table(self):
        out = self.markdown()
        self.assertIn("docs/techdebt/2026-09-01-a-debt-with-a-really-long-file-name-for-the-table.md", out)

    def test_markdown_rows_follow_the_reason_groups(self):
        table = [line for line in self.markdown().splitlines() if line.startswith("| ")][1:]
        self.assertEqual([line.split(" | ")[0] for line in table], ["| 1", "| 2", "| 3"])
        self.assertIn("specs/004-done", table[0])

    def test_a_cell_carries_no_control_characters(self):
        self.assertEqual(rv.cell("a\x1b[2Jb\rc\x7f|d"), "a [2Jb c \\|d")

    def test_empty_revision_says_so(self):
        repo = Repo()
        try:
            repo.commit("init")
            r = run_scan("scan", "--repo", str(repo.path), "--today", TODAY, env=repo.env)
            self.assertIn("Недоделанного нет", r.stdout)
        finally:
            repo.close()


class MissingSourcesTest(unittest.TestCase):
    """A repo without docs/techdebt/ or specs/RETIRED.md is scanned and names what it skipped."""

    def setUp(self):
        self.repo = Repo()

    def tearDown(self):
        self.repo.close()

    def scan_exit_0(self):
        r = run_scan("scan", "--repo", str(self.repo.path), "--json", "--today", TODAY, env=self.repo.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_no_techdebt_directory_is_skipped_with_a_reason(self):
        self.repo.package("004-done", tasks=SESSION_MAP_DONE)
        self.repo.ledger(("003-dissolved", "dissolved"))
        self.repo.commit("init")
        skipped = self.scan_exit_0()["skipped"]
        self.assertIn("нет docs/techdebt/ — долгов нет", skipped)
        self.assertFalse([s for s in skipped if "RETIRED" in s], "the journal is there: only one source is missing")

    def test_no_journal_is_skipped_and_the_package_still_counts_as_live(self):
        self.repo.package("004-done", tasks=SESSION_MAP_DONE)
        self.repo.debt("2026-11-01-quiet", next_actor="none", closes=NOT_YET)
        self.repo.commit("init")
        result = self.scan_exit_0()
        self.assertIn("нет specs/RETIRED.md — журнал пуст, каждый пакет считается живым", result["skipped"])
        self.assertFalse([s for s in result["skipped"] if "techdebt" in s], "the debts are there: only one source is missing")
        row = by_ref(result)["specs/004-done"]
        self.assertEqual((row["kind"], row["reason"]), ("package", "ready-to-dissolve"))
        self.assertIn("gate:implement status:OK", row["detail"])


class AfterTest(unittest.TestCase):
    """`after:` read through the journal of /speckit-retire."""

    @classmethod
    def setUpClass(cls):
        r = cls.repo = Repo()
        r.package("004-live", tasks=TICKED_HALF)
        r.package("005-dissolved", tasks=TICKED_HALF)
        r.ledger(("005-dissolved", "dissolved"), ("002-gone", "dissolved"), ("002-gone", "retired"),
                 ("003-dropped", "abandoned"))
        for target in ("005-dissolved", "002-gone", "003-dropped", "004-live", "009-nowhere"):
            r.debt(f"2026-11-01-after-{target}", closes=f"after: specs/{target}")
        r.commit("init")
        cls.result = r.scan()
        cls.rows = by_ref(cls.result)
        cls.hidden = {h["ref"]: h["why"] for h in cls.result["hidden"]}

    @classmethod
    def tearDownClass(cls):
        cls.repo.close()

    def test_dissolved_or_retired_package_meets_the_condition(self):
        for target, event in (("005-dissolved", "dissolved"), ("002-gone", "retired")):
            row = self.rows[f"docs/techdebt/2026-11-01-after-{target}.md"]
            self.assertEqual(row["reason"], "closes-when-met")
            self.assertIn(event, row["detail"])

    def test_abandoned_package_meets_it_marked_as_cancelled(self):
        row = self.rows["docs/techdebt/2026-11-01-after-003-dropped.md"]
        self.assertEqual(row["reason"], "closes-when-met")
        self.assertIn("отменён", row["detail"])

    def test_live_package_hides_the_debt(self):
        ref = "docs/techdebt/2026-11-01-after-004-live.md"
        self.assertNotIn(ref, self.rows)
        self.assertIn("specs/004-live", self.hidden[ref])

    def test_package_neither_in_the_tree_nor_in_the_journal(self):
        self.assertEqual(self.rows["docs/techdebt/2026-11-01-after-009-nowhere.md"]["reason"], "after-unknown")


class OwnRepoTest(unittest.TestCase):
    """A check command runs only in an own repo — at most two authors over 30 days, ours among them."""

    CMD = "test -d .git"

    def setUp(self):
        self.repo = Repo()
        self.repo.debt("2026-11-01-check", closes=f"event: a fact — `{self.CMD}`")

    def tearDown(self):
        self.repo.close()

    def verdict(self):
        result = self.repo.scan()
        return result["own_repo"], result["authors_30d"], by_ref(result)["docs/techdebt/2026-11-01-check.md"]

    def assert_foreign(self, authors):
        own, count, row = self.verdict()
        self.assertEqual((own, count), (False, authors))
        self.assertEqual((row["reason"], row["detail"]), ("check-not-run", self.CMD))

    def test_two_authors_with_ours_is_own_and_addresses_ignore_case(self):
        self.repo.commit("mine", author="me@example.com")
        self.repo.commit("mine again", author="Me@Example.COM")
        self.repo.commit("theirs", author="other@example.com")
        own, count, row = self.verdict()
        self.assertEqual((own, count), (True, 2))
        self.assertEqual(row["reason"], "closes-when-met")

    def test_three_authors_counting_a_merge_is_foreign(self):
        r = self.repo
        r.commit("mine", author="me@example.com")
        base = r.git("rev-parse", "--abbrev-ref", "HEAD").strip()
        r.git("checkout", "-q", "-b", "side")
        r.write("side.txt", "s\n")
        r.commit("theirs", author="other@example.com")
        r.git("checkout", "-q", base)
        r.git("merge", "-q", "--no-ff", "-m", "merge", "side", env=commit_env("merger@example.com"))
        self.assert_foreign(3)

    def test_no_commit_in_30_days_is_foreign(self):
        self.repo.commit("old", author="me@example.com", when="2026-01-01T12:00:00")
        self.assert_foreign(0)

    def test_authors_without_our_address_are_foreign(self):
        self.repo.commit("theirs", author="other@example.com")
        self.assert_foreign(1)

    def test_empty_user_email_is_foreign(self):
        self.repo.commit("mine", author="me@example.com")
        self.repo.git("config", "user.email", "")
        self.assert_foreign(1)


class ChecksTest(unittest.TestCase):
    """Running event and measure commands in an own repo."""

    def setUp(self):
        r = self.repo = Repo()
        r.write(".gitignore", "ignored.log\n")
        r.write("a.txt", "a\n")
        r.write("b.txt", "b\n")
        r.commit("init", author="me@example.com")

    def tearDown(self):
        self.repo.close()

    def check(self, command, env=None, kind="event"):
        self.repo.debt("2026-11-01-check", closes=f"{kind}: a fact — `{command}`")
        if env:
            self.repo.env.update(env)
        return by_ref(self.repo.scan()).get("docs/techdebt/2026-11-01-check.md")

    def test_exit_0_meets_the_condition(self):
        row = self.check("echo all good; exit 0", kind="measure")
        self.assertEqual(row["reason"], "closes-when-met")
        self.assertIn("exit 0", row["detail"])
        self.assertIn("all good", row["detail"])

    def test_non_zero_exit_is_not_met(self):
        self.assertIsNone(self.check("exit 1"))

    def test_a_command_changing_the_tree_is_not_checked_and_not_rolled_back(self):
        self.repo.write("a.txt", "already modified\n")
        self.repo.write("untouched-untracked.txt", "u\n")
        row = self.check("echo more >> a.txt; echo n > new.txt; exit 0")
        self.assertEqual(row["reason"], "check-not-run")
        for name in ("a.txt", "new.txt"):
            self.assertIn(name, row["detail"])
        for name in ("b.txt", "untouched-untracked.txt", "2026-11-01-check.md"):
            self.assertNotIn(name, row["detail"])
        self.assertEqual((self.repo.path / "a.txt").read_text(), "already modified\nmore\n")
        self.assertTrue((self.repo.path / "new.txt").exists())

    def test_an_ignored_file_is_outside_the_check(self):
        self.assertEqual(self.check("echo x > ignored.log; exit 0")["reason"], "closes-when-met")

    def test_timeout_is_not_checked(self):
        row = self.check("sleep 5", env={"REVISION_CHECK_TIMEOUT": "1"})
        self.assertEqual(row["reason"], "check-not-run")
        self.assertIn("timeout", row["detail"])

    def test_a_child_in_its_own_session_holding_the_pipe_ends_in_a_timeout(self):
        # setsid takes the child out of the command's process group: the kill cannot reach it and it keeps stdout open.
        child = f"{shlex.quote(sys.executable)} -c 'import os, time; os.setsid(); time.sleep(8)'"
        started = time.monotonic()
        row = self.check(f"{child} & sleep 0.2; echo hi", env={"REVISION_CHECK_TIMEOUT": "1"})
        self.assertLess(time.monotonic() - started, 5, "the scan waited for a process it cannot kill")
        self.assertEqual(row["reason"], "check-not-run")
        self.assertIn("timeout", row["detail"])

    def test_exhausted_budget_leaves_the_rest_unchecked(self):
        # Entries run in file order: the first one eats the whole budget.
        self.repo.debt("2026-11-01-slow", closes="event: a — `sleep 3`")
        self.repo.debt("2026-11-02-second", closes="event: b — `exit 0`")
        self.repo.env["REVISION_CHECKS_BUDGET"] = "1"
        rows = by_ref(self.repo.scan())
        self.assertEqual(rows["docs/techdebt/2026-11-01-slow.md"]["reason"], "check-not-run")
        second = rows["docs/techdebt/2026-11-02-second.md"]
        self.assertEqual(second["reason"], "check-not-run")
        self.assertIn("время ревизии исчерпано", second["detail"])

    def test_first_output_line_is_cut_to_200_characters(self):
        row = self.check("printf '%0300d\\n' 0; echo second line; exit 0")
        self.assertIn("0" * 200, row["detail"])
        self.assertNotIn("0" * 201, row["detail"])
        self.assertNotIn("second line", row["detail"])

    def test_decision_waits_with_name_and_age(self):
        self.repo.debt("2026-11-01-check", filed="2026-10-01", closes="decision: product owner", next_actor="business")
        row = by_ref(self.repo.scan())["docs/techdebt/2026-11-01-check.md"]
        self.assertEqual(row["reason"], "waiting-decision")
        self.assertIn("product owner", row["detail"])
        self.assertIn("38", row["detail"])

    def test_control_characters_of_the_first_line_become_spaces(self):
        row = self.check(r"printf 'a\033[31mred\rover\tend\n'; exit 0")
        self.assertIn("exit 0 · a [31mred over end", row["detail"])
        self.assertNotRegex(row["detail"], "[\x00-\x1f\x7f-\x9f]")

    def test_a_name_git_would_read_as_quoted_hides_no_other_change(self):
        # `git hash-object --stdin-paths` failed the whole batch on such a name, and every file got one mark.
        self.repo.write('"quoted.txt', "q\n")
        self.repo.write("a.txt", "already modified\n")
        row = self.check("echo more >> a.txt; exit 0")
        self.assertEqual(row["reason"], "check-not-run")
        self.assertIn("a.txt", row["detail"])
        self.assertNotIn("quoted", row["detail"])

    def test_no_checks_runs_nothing_and_says_so(self):
        self.repo.debt("2026-11-01-check", closes="event: a fact — `echo ran > marker; exit 0`")
        rows = by_ref(self.repo.scan("--no-checks"))
        row = rows["docs/techdebt/2026-11-01-check.md"]
        self.assertEqual(row["reason"], "check-not-run")
        self.assertIn("повторном проходе", row["detail"])
        self.assertIn("echo ran > marker", row["detail"])
        self.assertFalse((self.repo.path / "marker").exists())

    def test_a_command_detaching_head_is_named(self):
        row = self.check("git checkout -q --detach")
        self.assertEqual(row["reason"], "check-not-run")
        self.assertIn("HEAD сдвинулся", row["detail"])
        self.assertIn("→ detached@", row["detail"])

    def test_a_command_switching_to_an_orphan_branch_is_named(self):
        row = self.check("git checkout -q --orphan o")
        self.assertEqual(row["reason"], "check-not-run")
        self.assertIn("HEAD сдвинулся", row["detail"])
        self.assertIn("→ o@unborn", row["detail"])

    def test_a_change_made_by_one_command_is_not_charged_to_the_next(self):
        # Entries run in file order; the second one reuses the tree the first one left as its "before".
        self.repo.debt("2026-11-01-first", closes="event: a — `echo x >> a.txt`")
        self.repo.debt("2026-11-02-second", closes="event: b — `exit 0`")
        rows = by_ref(self.repo.scan())
        first = rows["docs/techdebt/2026-11-01-first.md"]
        self.assertEqual(first["reason"], "check-not-run")
        self.assertIn("a.txt", first["detail"])
        second = rows["docs/techdebt/2026-11-02-second.md"]
        self.assertEqual(second["reason"], "closes-when-met")
        self.assertNotIn("a.txt", second["detail"])

    def test_a_command_moving_head_on_a_clean_tree_is_not_checked_and_not_rolled_back(self):
        # Nothing differs from HEAD before or after, yet the checkout rewrote a tracked file.
        self.repo.git("checkout", "-qb", "side")
        self.repo.write("a.txt", "side\n")
        self.repo.commit("side", author="me@example.com")
        self.repo.git("checkout", "-q", "-")
        row = self.check("git checkout -q side")
        self.assertEqual(row["reason"], "check-not-run")
        self.assertIn("HEAD сдвинулся", row["detail"])
        self.assertIn("side@", row["detail"])
        self.assertEqual((self.repo.path / "a.txt").read_text(), "side\n")

    def test_a_command_committing_on_a_clean_tree_is_not_checked(self):
        # The new file is in neither listing afterwards: it is committed, and it was absent before.
        row = self.check("echo x > f && git add f && git commit -qm x")
        self.assertEqual(row["reason"], "check-not-run")
        self.assertIn("HEAD сдвинулся", row["detail"])
        self.assertEqual(self.repo.git("log", "-1", "--format=%s").strip(), "x")

    def test_a_command_switching_branch_on_the_same_commit_is_not_checked(self):
        row = self.check("git checkout -q -b elsewhere")
        self.assertEqual(row["reason"], "check-not-run")
        self.assertIn("HEAD сдвинулся", row["detail"])
        self.assertIn("elsewhere@", row["detail"])

    def test_a_head_move_by_one_command_is_not_charged_to_the_next(self):
        self.repo.debt("2026-11-01-first", closes="event: a — `echo x > f && git add f && git commit -qm x`")
        self.repo.debt("2026-11-02-second", closes="event: b — `exit 0`")
        rows = by_ref(self.repo.scan())
        first = rows["docs/techdebt/2026-11-01-first.md"]
        self.assertEqual(first["reason"], "check-not-run")
        self.assertIn("HEAD сдвинулся", first["detail"])
        second = rows["docs/techdebt/2026-11-02-second.md"]
        self.assertEqual(second["reason"], "closes-when-met")
        self.assertNotIn("HEAD", second["detail"])


# What the largest output of a check may cost the scan, in megabytes of resident memory.
MEMORY_CEILING_MB = 100
# Runs in a fresh interpreter, whose peak resident size is then the check's own.
MEMORY_PROBE = """
import importlib.util, resource, sys
spec = importlib.util.spec_from_file_location("revision", sys.argv[1])
rv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rv)
code, line = rv.run_check(".", sys.argv[2], 60)
peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
print(code, len(line), peak / (1 << 20 if sys.platform == "darwin" else 1 << 10))
"""


class RunCheckTest(unittest.TestCase):
    """run_check on its own: what a check may do to the scan that runs it."""

    def setUp(self):
        self.cwd = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.cwd)

    def test_the_output_is_not_kept_beyond_its_first_line(self):
        r = subprocess.run([sys.executable, "-I", "-c", MEMORY_PROBE, str(SCRIPT), "head -c 400000000 /dev/zero"],
                           cwd=self.cwd, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        code, width, peak_mb = r.stdout.split()
        self.assertEqual((code, width), ("0", "200"))
        self.assertLess(float(peak_mb), MEMORY_CEILING_MB)

    def test_the_first_line_of_four_byte_characters_is_cut_by_characters(self):
        glyph = "\U0001d518"
        code, line = rv.run_check(self.cwd, f"printf '{glyph}%.0s' $(seq 300); echo; echo second", 10)
        self.assertEqual((code, line), (0, glyph * 200))

    def test_a_kill_the_system_refuses_does_not_crash_the_scan(self):
        for refusal in (PermissionError, ProcessLookupError):
            with self.subTest(refusal.__name__), mock.patch.object(rv.os, "killpg", side_effect=refusal):
                self.assertEqual(rv.run_check(self.cwd, "sleep 1", 0.2), (None, ""))

    def test_a_command_that_exits_while_a_child_of_its_group_holds_the_pipe_is_a_timeout(self):
        started = time.monotonic()
        self.assertEqual(rv.run_check(self.cwd, "sleep 8 & echo hi", 1), (None, ""))
        self.assertLess(time.monotonic() - started, 5)


# Split so that a scan of ~/.claude does not read this file's own fixtures as pointers to deleted entries.
POINTER = "techdebt: " + "docs/techdebt/{}.md"


class PointerTest(unittest.TestCase):
    """A code pointer naming a debt entry that is gone is a row; inside docs/ and specs/ it is not looked for."""

    @classmethod
    def setUpClass(cls):
        r = cls.repo = Repo()
        r.debt("2026-11-01-live", closes=NOT_YET, next_actor="none")
        r.write("src/app.py", f"x = 1\n# {POINTER.format('2026-11-01-gone')}\n# {POINTER.format('2026-11-01-live')}\n")
        r.write("docs/specs/notes.md", f"See {POINTER.format('2026-11-01-gone-in-docs')}.\n")
        r.write("specs/notes.md", f"See {POINTER.format('2026-11-01-gone-in-specs')}.\n")
        r.commit("init")
        r.write("scratch.py", f"# {POINTER.format('2026-11-01-gone-untracked')}\n")
        cls.result = r.scan()
        cls.pointers = [row for row in cls.result["rows"] if row["kind"] == "pointer"]

    @classmethod
    def tearDownClass(cls):
        cls.repo.close()

    def test_pointer_to_a_missing_entry_is_dangling(self):
        self.assertEqual(self.pointers, [{"kind": "pointer", "ref": "src/app.py:2", "reason": "dangling-pointer",
                                          "detail": "нет docs/techdebt/2026-11-01-gone.md"}])

    def test_pointer_to_an_existing_entry_is_no_row(self):
        self.assertNotIn("live", json.dumps(self.pointers))

    def test_docs_specs_and_untracked_files_are_not_searched(self):
        found = json.dumps(self.result, ensure_ascii=False)
        for where in ("in-docs", "in-specs", "untracked"):
            self.assertNotIn(f"2026-11-01-gone-{where}", found)

    def test_a_dangling_pointer_takes_no_postponement(self):
        self.assertEqual(self.result["hidden"], [])


# The 10 s budget of revision.py's docstring is held by the bound on processes per package; the
# clock only catches a gross regression, with room for a loaded machine.
WALL_CLOCK_CEILING = 30


class SpeedTest(unittest.TestCase):
    """The cost of a scan without check commands grows by a constant number of processes per package."""

    def test_thirty_packages_and_thirty_debts(self):
        r = Repo()
        try:
            states = (SESSION_MAP_DONE, TICKED_HALF, TICKED_NONE)
            keys = [f"{100 + n:03d}-p{n}" for n in range(30)]
            for n, key in enumerate(keys):
                r.package(key, tasks=states[n % 3])
                closes = (f"after: specs/{key}", "decision: business", None)[n % 3]
                r.debt(f"2026-10-{1 + n % 28:02d}-d{n}", closes=closes)
            r.debt("2026-10-30-after-gone", closes="after: specs/099-gone")
            r.ledger(*[(keys[n], "dissolved") for n in range(0, 30, 5)])
            r.commit("init", author="me@example.com")
            started = time.monotonic()
            with mock.patch.object(rv, "run_script", wraps=rv.run_script) as ran:
                result = rv.scan(str(r.path), [], datetime.date(2026, 11, 8))
            self.assertLess(time.monotonic() - started, WALL_CLOCK_CEILING)
            self.assertTrue(result["rows"])
            calls = [(c.args[0], c.args[1]) for c in ran.call_args_list]
            self.assertEqual([args for script, args in calls if script == rv.LEDGER_SH], [["states"]],
                             "the journal is read once, `after:` included")
            per_package = {}
            for script, args in calls:
                if script != rv.LEDGER_SH:
                    key = args[2][len("specs/"):] if script == rv.GATES_SH else args[1]
                    per_package[key] = per_package.get(key, 0) + 1
            self.assertLessEqual(set(per_package), set(keys))
            self.assertLessEqual(max(per_package.values()), 2)
            dissolved = {keys[n] for n in range(0, 30, 5)}
            self.assertFalse(dissolved & set(per_package), "a package the journal decides is not probed further")
        finally:
            r.close()


if __name__ == "__main__":
    unittest.main()
