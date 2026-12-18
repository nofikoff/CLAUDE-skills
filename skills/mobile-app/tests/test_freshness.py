"""Freshness of the /mobile-app references (contract.md §Freshness) and scripts/freshness.py.

Run: pytest ~/.claude/skills/mobile-app/tests -q
"""
import datetime
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from common import DOMAINS, PATTERNS, REFS, SCRIPTS, STACK, STORE, TODAY, add_months, read, script, tables

DATE = r"^\d{4}-\d{2}-\d{2}$"


def dated_rows(path):
    return [dict(zip(h, r)) for h, rows in tables(read(path)) if "checked" in h for r in rows]


class ReferenceDatesTest(unittest.TestCase):
    def test_every_table_of_store_and_stack_carries_both_dates(self):
        for path in (STORE, STACK):
            for header, rows in tables(read(path)):
                with self.subTest(file=path.name, header=header[:3]):
                    self.assertIn("checked", header)
                    self.assertIn("recheck_after", header)
                    self.assertTrue(rows)

    def test_every_dated_row_has_valid_dates_in_order(self):
        for path in [STORE, STACK, PATTERNS] + sorted(DOMAINS.glob("*.md")):
            for row in dated_rows(path):
                with self.subTest(file=path.name, id=row.get("id")):
                    self.assertRegex(row["checked"], DATE)
                    self.assertRegex(row["recheck_after"], DATE)
                    checked = datetime.date.fromisoformat(row["checked"])
                    recheck = datetime.date.fromisoformat(row["recheck_after"])
                    self.assertLess(checked, recheck)
                    self.assertLessEqual(checked, datetime.date.today())

    def test_offsets_follow_the_contract(self):
        cases = [(STACK, 3), (STORE, 6), (PATTERNS, 12)] + [(p, 12) for p in sorted(DOMAINS.glob("*.md"))]
        for path, months in cases:
            for row in dated_rows(path):
                checked = datetime.date.fromisoformat(row["checked"])
                recheck = datetime.date.fromisoformat(row["recheck_after"])
                with self.subTest(file=path.name, id=row["id"]):
                    self.assertLessEqual(recheck, add_months(checked, months))

    def test_a_store_deadline_inside_the_window_is_the_recheck_date(self):
        for row in dated_rows(STORE):
            checked = datetime.date.fromisoformat(row["checked"])
            limit = add_months(checked, 6)
            deadline = row["deadline"]
            expected = limit
            if deadline != "—":
                d = datetime.date.fromisoformat(deadline)
                if checked < d < limit:
                    expected = d
            with self.subTest(id=row["id"]):
                self.assertEqual(row["recheck_after"], expected.isoformat())

    def test_month_arithmetic_clamps_to_the_last_day(self):
        self.assertEqual(add_months(datetime.date(2026, 11, 29), 3), datetime.date(2027, 2, 28))
        self.assertEqual(add_months(datetime.date(2026, 11, 29), 6), datetime.date(2027, 5, 29))


class FreshnessScriptTest(unittest.TestCase):
    def setUp(self):
        self.mod = script("freshness")
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(SCRIPTS / "freshness.py"), *args], capture_output=True, text=True)

    def test_the_skill_references_have_no_format_problems(self):
        _, problems = self.mod.scan(REFS, datetime.date.fromisoformat(TODAY))
        self.assertEqual(problems, [])

    def test_nothing_is_stale_on_the_reading_date(self):
        r = self.run_cli("--today", TODAY)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, f"Устаревших фактов нет на {TODAY}.\n")

    def test_a_later_date_finds_the_store_deadline_and_every_stack_version(self):
        today = datetime.date(2027, 3, 1)
        facts, _ = self.mod.scan(REFS, today)
        stale = self.mod.expired(facts, today)
        ids = {(f.file, f.id) for f in stale}
        self.assertIn(("store.md", "GP-16KB"), ids)
        self.assertIn(("store.md", "GP-SUBS-ELIGIBILITY"), ids)
        self.assertNotIn(("store.md", "GP-TARGET-API"), ids, "a store rule lives six months")
        stack_ids = {r["id"] for r in dated_rows(STACK)}
        self.assertEqual({i for f, i in ids if f == "stack.md"}, stack_ids)
        self.assertEqual([f.recheck_after for f in stale], sorted(f.recheck_after for f in stale))
        out = self.run_cli("--today", "2027-03-01").stdout.splitlines()
        self.assertEqual(out[0], f"Устаревшие факты (recheck_after раньше 2027-03-01): {len(stale)}")
        self.assertIn("  store.md GP-16KB  recheck_after 2027-02-01, checked 2026-11-29", out)

    def test_the_day_itself_is_not_stale(self):
        today = datetime.date(2027, 2, 1)
        facts, _ = self.mod.scan(REFS, today)
        self.assertNotIn("GP-16KB", {f.id for f in self.mod.expired(facts, today)})

    def test_a_broken_reference_tree_is_reported(self):
        refs = self.tmp / "refs"
        (refs / "domains").mkdir(parents=True)
        (refs / "store.md").write_text(
            "# Store\n\n| id | requirement |\n|---|---|\n| A | без дат |\n", encoding="utf-8")
        (refs / "domains" / "x.md").write_text(
            "| id | fact | checked | recheck_after |\n|---|---|---|---|\n"
            "| B | плохая дата | 2026-13-01 | 2027-01-01 |\n| C | порядок | 2026-11-29 | 2026-11-01 |\n"
            "| D | будущее | 2030-01-01 | 2031-01-01 |\n"
            "```\n| id | checked | recheck_after |\n|---|---|---|\n| E | x | y |\n```\n", encoding="utf-8")
        facts, problems = self.mod.scan(refs, datetime.date.fromisoformat(TODAY))
        texts = [(p.file, p.text) for p in problems]
        self.assertIn(("store.md", "таблица без колонок checked и recheck_after"), texts)
        self.assertIn(("stack.md", "файла нет"), texts)
        self.assertIn(("domains/x.md", "checked не дата YYYY-MM-DD: 2026-13-01"), texts)
        self.assertIn(("domains/x.md", "recheck_after не позже checked"), texts)
        self.assertIn(("domains/x.md", "checked позже сегодняшней даты"), texts)
        self.assertNotIn("E", {f.id for f in facts}, "a table inside a code fence is not a table")
        out = self.run_cli("--refs", str(refs), "--today", TODAY).stdout
        self.assertIn("Нарушения формата (5):", out)

    def test_a_patterns_table_without_dates_is_not_a_problem(self):
        refs = self.tmp / "refs"
        shutil.copytree(REFS, refs)
        (refs / "patterns.md").write_text("| a | b |\n|---|---|\n| 1 | 2 |\n", encoding="utf-8")
        _, problems = self.mod.scan(refs, datetime.date.fromisoformat(TODAY))
        self.assertEqual(problems, [])

    def test_usage_errors_exit_2(self):
        self.assertEqual(self.run_cli("--today", "2026-02-30").returncode, 2)
        self.assertEqual(self.run_cli("--refs", str(self.tmp / "missing")).returncode, 2)


if __name__ == "__main__":
    unittest.main()
