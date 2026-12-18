"""Tests for the link of seo_status.py with its neighbour skill /landing.

Run: python3 -m unittest discover -s ~/.claude/skills/seo/tests -v

Both status scripts are copied into a throwaway skills/ tree, so each finds its neighbour next to itself; a fake
neighbour is a file at the same path. The helper is a copy of the one in the /landing tests: the suites do not import
each other, as the skills do not (ADR-017).
"""
import json
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from test_seo_status import Project

SKILLS = Path(__file__).resolve().parent.parent.parent
TODAY = "2026-10-07"
HANDOFF = "Передано из /landing"
KEYS = ("page", "block", "problem", "severity", "command")
GOOD = {"page": "service-a-price", "block": "seo-h1", "problem": "H1 не содержит запрос кластера", "severity": "medium",
        "command": "/seo page service-a-price"}
COLUMNS = ["| block | problem | basis | severity | action_type | owner | action |", "|---|---|---|---|---|---|---|"]

FAKE = """import json, sys, time
if {marker!r}:
    open({marker!r}, "w").write("called")
if {argv_file!r}:
    open({argv_file!r}, "a").write(json.dumps([sys.executable] + sys.argv[1:]) + "\\n")
sys.stderr.write({stderr!r})
time.sleep({sleep!r})
if "--handoffs" in sys.argv:
    sys.stdout.write({handoffs!r})
    sys.exit({handoffs_code!r})
sys.stdout.write({next_line!r})
sys.exit({next_code!r})
"""


def install(dest, neighbour=True):
    """<dest>/skills/<name>/scripts for /seo and, unless left out, /landing; no bytecode of another interpreter."""
    for name in ("seo", "landing") if neighbour else ("seo",):
        shutil.copytree(SKILLS / name / "scripts", dest / "skills" / name / "scripts",
                        ignore=shutil.ignore_patterns("__pycache__"))
    return dest / "skills"


def fake_landing(skills, handoffs="", next_line="/landing audit <page>\n", code=0, sleep=0, stderr="", marker="",
                 argv_file="", handoffs_code=None, next_code=None):
    """`code` is the exit code of both calls unless `handoffs_code` or `next_code` says otherwise."""
    path = skills / "landing" / "scripts" / "landing_status.py"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(FAKE.format(
        handoffs=handoffs, next_line=next_line, sleep=sleep, stderr=stderr, marker=marker, argv_file=argv_file,
        handoffs_code=code if handoffs_code is None else handoffs_code, next_code=code if next_code is None else next_code),
        encoding="utf-8")


def without_neighbour(out):
    """The status minus its last line when that is the neighbour's: everything else must not depend on the neighbour."""
    lines = out.rstrip("\n").split("\n")
    if lines[-1].startswith("Соседний скилл:"):
        lines.pop()
        if lines and lines[-1] == "":
            lines.pop()
    return "\n".join(lines) + "\n"


def jsonl(*records):
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records)


def audit_row(block, owner, problem="проблема", severity="medium"):
    return f"| {block} | {problem} | эвристика | {severity} | fix | {owner} | действие |"


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()
        self.skills = install(self.tmp / "install")
        self.p = Project(self.tmp / "proj")
        self.p.write("src/page.astro", "<h1>x</h1>\n")
        self.p.commit()
        self.sha = self.p.git("rev-parse", "HEAD").strip()

    def tearDown(self):
        self._tmp.cleanup()

    def seo(self, *args, skills=None):
        script = (skills or self.skills) / "seo" / "scripts" / "seo_status.py"
        cmd = [sys.executable, str(script), "--root", str(self.p.path), "--today", TODAY, *args]
        r = subprocess.run(cmd, cwd=self.p.path, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def audit(self, *rows, page="service-a-price"):
        head = [f"# Audit: {page}", "", "**Date:** 2026-10-01", f"**Commit:** {self.sha}", "**Files:** `src/page.astro`", "",
                "## Findings"]
        self.p.write(f"docs/landing/audits/{page}.md", "\n".join(head + COLUMNS + list(rows)) + "\n")

    def baseline(self):
        """The status next to a healthy neighbour with nothing to hand over."""
        fake_landing(self.skills)
        return without_neighbour(self.seo())

    def last_line(self, out):
        return out.rstrip("\n").split("\n")[-1]

    def note(self, reason):
        return f"Соседний скилл: /landing недоступен — {reason}"


class HandoffBlockTest(Base):
    def test_a_seo_finding_is_shown_with_its_command_and_a_landing_finding_is_not(self):
        self.audit(audit_row("first-screen", "/landing", problem="кнопка записи ниже первого экрана"),
                   audit_row("seo-h1", "/seo page service-a-price", problem="H1 не содержит запрос кластера"))
        out = self.seo()
        self.assertIn(f"{HANDOFF} (1):\n  service-a-price · seo-h1 — H1 не содержит запрос кластера → `/seo page service-a-price`\n", out)
        self.assertNotIn("кнопка записи ниже первого экрана", out)

    def test_findings_of_several_audits_are_listed_in_the_order_the_neighbour_gave(self):
        self.audit(audit_row("seo-internal-links", "/seo audit internal-links", problem="нет ссылки на обзорную"), page="b-page")
        self.audit(audit_row("seo-title", "/seo page a-page", problem="title длиннее 60 знаков"), page="a-page")
        out = self.seo()
        self.assertIn(f"{HANDOFF} (2):\n  a-page · seo-title — title длиннее 60 знаков → `/seo page a-page`\n"
                      "  b-page · seo-internal-links — нет ссылки на обзорную → `/seo audit internal-links`\n", out)

    def test_the_block_stands_before_the_contract_violations(self):
        self.audit(audit_row("seo-h1", "/seo page service-a-price"))
        self.p.write("docs/seo/briefs/Facade.md", "# Brief\n")  # a naming violation: one line, whatever check-brief finds in a brief
        out = self.seo()
        self.assertIn("Нарушения контракта (1):", out)
        self.assertLess(out.index(HANDOFF), out.index("Нарушения контракта"))

    def test_no_block_without_seo_findings(self):
        self.assertNotIn(HANDOFF, self.seo())
        self.audit(audit_row("first-screen", "/landing"))
        self.assertNotIn(HANDOFF, self.seo())

    def test_a_row_that_breaks_the_landing_contract_is_not_handed_over(self):
        self.audit(audit_row("seo-h1", "/seo core"), audit_row("seo-h1", "/seo page service-a-price", severity="urgent"))
        self.assertNotIn(HANDOFF, self.seo())

    def test_handed_over_findings_do_not_move_the_next_mode(self):
        before = self.seo()
        self.audit(audit_row("seo-h1", "/seo page service-a-price"))
        out = self.seo()
        block = f"{HANDOFF} (1):\n  service-a-price · seo-h1 — проблема → `/seo page service-a-price`\n\n"
        self.assertIn(block, out)
        self.assertIn("Следующий режим: `domain`", out)
        self.assertEqual(without_neighbour(out.replace(block, "")), without_neighbour(before))


class NeighbourFailureTest(Base):
    """A neighbour that is missing, crashes, hangs or answers off-format costs /seo its block and nothing else."""

    def test_neighbour_not_installed(self):
        alone = install(self.tmp / "alone", neighbour=False)
        self.assertEqual(without_neighbour(self.seo(skills=alone)), self.baseline())

    def test_handoffs_that_are_not_the_documented_format(self):
        good = json.dumps(GOOD, ensure_ascii=False)
        cases = {
            "not json": "oops\n",
            "empty line": "\n",
            "blank line between records": good + "\n\n" + good + "\n",
            "json array": "[1]\n",
            "json string": '"seo"\n',
            "key missing": jsonl({k: GOOD[k] for k in KEYS[:-1]}),
            "value not a string": jsonl(dict(GOOD, command=5)),
            "one bad line spoils the answer": good + "\nnot json\n",
        }
        baseline = self.baseline()
        for name, handoffs in cases.items():
            with self.subTest(name):
                fake_landing(self.skills, handoffs=handoffs)
                out = self.seo()
                self.assertNotIn(HANDOFF, out)
                self.assertEqual(self.last_line(out), self.note("ответ не по формату"))
                self.assertEqual(without_neighbour(out), baseline)

    def test_neighbour_exiting_non_zero_even_with_valid_output(self):
        baseline = self.baseline()
        fake_landing(self.skills, handoffs=jsonl(GOOD), code=1)
        out = self.seo()
        self.assertNotIn(HANDOFF, out)
        self.assertEqual(without_neighbour(out), baseline)

    def test_a_key_beyond_the_five_is_allowed(self):
        fake_landing(self.skills, handoffs=jsonl(dict(GOOD, extra=1)))
        self.assertIn(f"{HANDOFF} (1):\n  service-a-price · seo-h1 — H1 не содержит запрос кластера → `/seo page service-a-price`\n", self.seo())

    def test_stderr_of_the_neighbour_is_not_printed_on_success_or_failure(self):
        for code in (0, 1):
            with self.subTest(code=code):
                fake_landing(self.skills, handoffs=jsonl(GOOD), stderr="SECRET-STDERR", code=code)
                self.assertNotIn("SECRET-STDERR", self.seo())

    def test_a_real_neighbour_with_nothing_to_hand_over_changes_nothing(self):
        real = without_neighbour(self.seo())
        self.assertEqual(real, self.baseline())


class NeighbourLineTest(Base):
    """«Соседний скилл» is the last line; one note, with the first reason, replaces it and the block."""

    def test_a_healthy_landing_names_its_next_command_on_the_last_line(self):
        out = self.seo()
        self.assertTrue(out.endswith("\n\nСледующий режим: `domain`\n\nСоседний скилл: /landing audit <page>\n"), out)

    def test_the_line_is_the_neighbours_line_unchanged(self):
        fake_landing(self.skills, next_line="/landing draft service-a-price first-screen\n")
        self.assertEqual(self.last_line(self.seo()), "Соседний скилл: /landing draft service-a-price first-screen")

    def test_both_calls_get_the_same_root_date_and_interpreter(self):
        argv = self.tmp / "argv.jsonl"
        fake_landing(self.skills, argv_file=str(argv))
        self.seo()
        calls = [json.loads(l) for l in argv.read_text(encoding="utf-8").splitlines()]
        tail = ["--root", str(self.p.path), "--today", TODAY]
        self.assertEqual(calls, [[sys.executable, "--handoffs"] + tail, [sys.executable, "--next"] + tail])

    def test_each_failure_names_its_reason_and_leaves_the_rest_of_the_status_as_it_was(self):
        baseline = self.baseline()
        cases = [
            ("exit 1", dict(code=1), "завершился с кодом 1"),
            ("two lines", dict(next_line="/landing audit a\n/landing audit b\n"), "ответ не по формату"),
            ("empty output", dict(next_line=""), "ответ не по формату"),
            ("blank line", dict(next_line="\n"), "ответ не по формату"),
            ("not installed", None, "не установлен"),
        ]
        for name, kw, reason in cases:
            with self.subTest(name):
                if kw is None:
                    shutil.rmtree(self.skills / "landing")
                else:
                    fake_landing(self.skills, **kw)
                out = self.seo()
                self.assertEqual(self.last_line(out), self.note(reason))
                self.assertEqual(without_neighbour(out), baseline)

    def test_a_partial_failure_gives_one_note_with_the_reason_of_the_first_and_no_block(self):
        baseline = self.baseline()
        cases = [
            ("handoffs fail, next fine", dict(handoffs_code=3), "завершился с кодом 3"),
            ("handoffs fine, next fails", dict(handoffs=jsonl(GOOD), next_code=4), "завершился с кодом 4"),
            ("both fail", dict(handoffs_code=3, next_code=4), "завершился с кодом 3"),
        ]
        for name, kw, reason in cases:
            with self.subTest(name):
                fake_landing(self.skills, **kw)
                out = self.seo()
                self.assertNotIn(HANDOFF, out)
                self.assertEqual(out.count("Соседний скилл:"), 1)
                self.assertEqual(self.last_line(out), self.note(reason))
                self.assertEqual(without_neighbour(out), baseline)

    def test_a_hanging_neighbour_is_cut_off_at_five_seconds(self):
        baseline = self.baseline()
        fake_landing(self.skills, handoffs=jsonl(GOOD), sleep=10)
        t = time.monotonic()
        out = self.seo()
        self.assertLess(time.monotonic() - t, 7)
        self.assertNotIn(HANDOFF, out)
        self.assertEqual(self.last_line(out), self.note("не ответил за 5 с"))
        self.assertEqual(without_neighbour(out), baseline)

    def test_the_five_seconds_are_one_budget_for_both_calls(self):
        # 3 s + 3 s would pass with a budget per call; with one budget the second call is cut off and the block drops with it.
        baseline = self.baseline()
        fake_landing(self.skills, handoffs=jsonl(GOOD), sleep=3)
        t = time.monotonic()
        out = self.seo()
        self.assertLess(time.monotonic() - t, 7)
        self.assertEqual(self.last_line(out), self.note("не ответил за 5 с"))
        self.assertNotIn(HANDOFF, out)
        self.assertEqual(without_neighbour(out), baseline)

    def test_both_calls_of_a_healthy_neighbour_fit_the_budget(self):
        t = time.monotonic()
        self.seo()
        self.assertLess(time.monotonic() - t, 5)


class NextFlagTest(Base):
    def test_next_is_one_line_and_never_calls_the_neighbour(self):
        marker = self.tmp / "called"
        fake_landing(self.skills, handoffs=jsonl(GOOD), marker=str(marker))
        self.assertEqual(self.seo("--next"), "/seo domain\n")
        self.assertFalse(marker.exists())
        self.seo()
        self.assertTrue(marker.exists(), "the full status is the one that calls the neighbour")


if __name__ == "__main__":
    unittest.main()
