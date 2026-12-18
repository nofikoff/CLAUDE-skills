"""freshness.py: output format, offsets per file and format problems (FR-009, FR-010).

Run: pytest ~/.claude/skills/product-baseline/tests -q
"""
import datetime
import tempfile
import unittest
from pathlib import Path

from common import FACT_FILES, FIX_REFS, REFS, TODAY, add_months, copy_tree, md_tables, read, run

LIMITS = {"law": 6, "vendors": 3, "benchmarks": 12}


class OutputTest(unittest.TestCase):
    def test_no_stale_facts_on_the_fixture_date(self):
        out = run("freshness.py", "--refs", FIX_REFS, "--today", "2026-12-06")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), "Устаревших фактов нет на 2026-12-06.")

    def test_stale_facts_are_listed_oldest_first(self):
        out = run("freshness.py", "--refs", FIX_REFS, "--today", "2027-07-01")
        self.assertEqual(out.stdout.splitlines(), [
            "Устаревшие факты (recheck_after раньше 2027-07-01): 2",
            "  vendors.md tracker  recheck_after 2027-03-06, checked 2026-12-06",
            "  law.md eu-withdrawal  recheck_after 2027-06-06, checked 2026-12-06",
        ])

    def test_far_future_makes_every_real_fact_stale(self):
        out = run("freshness.py", "--today", "2099-01-01")
        rows = sum(len(rows) for p in FACT_FILES.values() for _, h, rows in md_tables(read(p)) if "checked" in h)
        self.assertIn(f"): {rows}", out.stdout.splitlines()[0])

    def test_bad_date_argument_is_a_usage_error(self):
        self.assertEqual(run("freshness.py", "--today", "2026-13-01").returncode, 2)


class FormatTest(unittest.TestCase):
    def broken(self, file, old, new):
        tmp = Path(tempfile.mkdtemp()) / "refs"
        copy_tree(FIX_REFS, tmp)
        path = tmp / file
        path.write_text(read(path).replace(old, new), encoding="utf-8")
        return run("freshness.py", "--refs", tmp, "--today", "2026-12-06").stdout

    def test_recheck_past_the_file_limit_is_reported(self):
        out = self.broken("vendors.md", "2027-03-06", "2027-04-06")
        self.assertIn("vendors.md:5 — recheck_after позже checked + 3 мес.", out)

    def test_recheck_not_after_checked_is_reported(self):
        self.assertIn("recheck_after не позже checked", self.broken("law.md", "2027-06-06", "2026-12-06"))

    def test_bad_date_cell_is_reported(self):
        self.assertIn("checked не дата YYYY-MM-DD: 06.12.2026",
                      self.broken("benchmarks.md", "| 2026-12-06 | 2027-12-06", "| 06.12.2026 | 2027-12-06"))

    def test_missing_file_is_reported(self):
        tmp = Path(tempfile.mkdtemp()) / "refs"
        copy_tree(FIX_REFS, tmp)
        (tmp / "benchmarks.md").unlink()
        self.assertIn("benchmarks.md — файла нет", run("freshness.py", "--refs", tmp).stdout)


class RealReferencesTest(unittest.TestCase):
    def test_real_references_have_no_format_problems(self):
        out = run("freshness.py", "--today", TODAY)
        self.assertNotIn("Нарушения формата", out.stdout, out.stdout)

    def test_every_fact_row_is_within_its_file_limit(self):
        for name, path in FACT_FILES.items():
            for _, header, rows in md_tables(read(path)):
                c, r = header.index("checked"), header.index("recheck_after")
                for n, cells in rows:
                    checked = datetime.date.fromisoformat(cells[c])
                    recheck = datetime.date.fromisoformat(cells[r])
                    self.assertLessEqual(recheck, add_months(checked, LIMITS[name]), f"{name}.md:{n}")
                    self.assertGreater(recheck, checked, f"{name}.md:{n}")


if __name__ == "__main__":
    unittest.main()
