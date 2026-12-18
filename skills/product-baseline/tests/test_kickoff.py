"""kickoff_plan.py: selection by profile (SC-001), merge with an existing plan (SC-002a), the Subglish case (SC-007).

Run: pytest ~/.claude/skills/product-baseline/tests -q
"""
import unittest

from common import FIX_REFS, FIXTURES, TODAY, checklist_items, holds, md_tables, read, run

PROFILES = FIXTURES / "profiles"


def plan_rows(stdout):
    """{id: (section, row-dict)} of a printed plan, the summary after `---` cut off."""
    text = stdout.split("\n---\n")[0]
    out = {}
    for heading, header, rows in md_tables(text):
        for _, cells in rows:
            row = dict(zip(header, cells))
            out[row["id"]] = (heading, row)
    return out


def answers_of(path):
    for _, header, rows in md_tables(read(path)):
        if header[:2] == ["flag", "answer"]:
            return {c[0]: {"yes": True, "no": False}.get(c[1]) for _, c in rows}
    return {}


class SelectionTest(unittest.TestCase):
    def check_selection(self, profile, refs=None):
        args = ["--profile", profile, "--today", TODAY] + (["--refs", refs] if refs else [])
        out = run("kickoff_plan.py", *args)
        self.assertEqual(out.returncode, 0, out.stderr)
        answers = answers_of(profile)
        text = read(refs / "checklist.md") if refs else None  # None: the real checklist
        expected = {row["id"] for _, _, row in checklist_items(text)
                    if row["stage"] != "retired" and holds(row["applies"], answers) is not False}
        rows = plan_rows(out.stdout)
        self.assertEqual(set(rows), expected)
        for _, _, row in checklist_items(text):
            if row["id"] in rows:
                self.assertEqual(rows[row["id"]][0], row["stage"], row["id"])
                unknown = holds(row["applies"], answers) is None
                self.assertEqual("условие не выяснено" in rows[row["id"]][1]["note"], unknown, row["id"])
        return out, rows

    def test_fixture_profile_selects_exactly_the_applicable_items(self):
        out, rows = self.check_selection(PROFILES / "full.md", FIX_REFS)
        self.assertEqual(rows["billing.3"][1]["note"], "условие не выяснено: micro")
        self.assertNotIn("billing.2", rows)  # retired

    def test_real_checklist_selection_on_the_subglish_profile(self):
        self.check_selection(PROFILES / "subglish.md")

    def test_subglish_plan_carries_the_report_a_problem_entry_point(self):
        out = run("kickoff_plan.py", "--profile", PROFILES / "subglish.md", "--today", TODAY)
        rows = plan_rows(out.stdout)
        self.assertIn("feedback.1", rows)
        self.assertIn("Сообщить о проблеме", rows["feedback.1"][1]["check"])
        self.assertEqual(rows["feedback.1"][0], "foundation")

    def test_all_items_start_planned_and_carry_the_checklist_owner(self):
        out = run("kickoff_plan.py", "--profile", PROFILES / "full.md", "--refs", FIX_REFS, "--today", TODAY)
        rows = plan_rows(out.stdout)
        owners = {row["id"]: row["owner"] for _, _, row in checklist_items(read(FIX_REFS / "checklist.md"))}
        for pid, (_, row) in rows.items():
            self.assertEqual(row["status"], "planned")
            self.assertEqual(row["owner"], owners[pid])


class OutputTest(unittest.TestCase):
    def test_plan_format_and_summary(self):
        out = run("kickoff_plan.py", "--profile", PROFILES / "full.md", "--refs", FIX_REFS, "--today", TODAY)
        lines = out.stdout.splitlines()
        self.assertEqual(lines[:4], ["# Product baseline plan", "",
                                     "**Profile:** [profile.md](profile.md) · 2026-12-06",
                                     "**Checklist:** ~/.claude/skills/product-baseline/references/checklist.md"])
        self.assertNotIn("## growth", out.stdout)  # empty stage is not printed
        self.assertEqual(lines[-2:], ["Пунктов: 4 (foundation 2, launch 2, growth 0); условие не выяснено: 1",
                                      "Соседи: /landing audit <page> (landing=yes)"])

    def test_stale_fact_marks_the_row(self):
        out = run("kickoff_plan.py", "--profile", PROFILES / "full.md", "--refs", FIX_REFS, "--today", "2027-07-01")
        self.assertEqual(plan_rows(out.stdout)["billing.1"][1]["note"],
                         "факт устарел: law.md:eu-withdrawal, checked 2026-12-06")

    def test_profile_problems_go_to_stderr_and_the_plan_still_prints(self):
        out = run("kickoff_plan.py", "--profile", PROFILES / "subglish.md", "--refs", FIX_REFS, "--today", TODAY)
        self.assertEqual(out.returncode, 0)
        self.assertIn("профиль: флага «business» нет в checklist §Profile questions", out.stderr)
        self.assertIn("feedback.1", plan_rows(out.stdout))


class MergeTest(unittest.TestCase):
    def setUp(self):
        out = run("kickoff_plan.py", "--profile", PROFILES / "rekickoff.md", "--plan",
                  PROFILES / "rekickoff-plan.md", "--refs", FIX_REFS, "--today", "2026-12-20")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.rows = plan_rows(out.stdout)
        self.old = plan_rows(read(PROFILES / "rekickoff-plan.md"))

    def test_no_row_is_removed(self):
        self.assertTrue(set(self.old) <= set(self.rows))

    def test_every_done_status_is_kept(self):
        for pid, (_, row) in self.old.items():
            if row["status"] == "done":
                self.assertEqual(self.rows[pid][1]["status"], "done", pid)

    def test_planned_row_that_stopped_applying_becomes_na_with_the_reason(self):
        self.assertEqual(self.rows["billing.3"][1]["status"], "n/a")
        self.assertEqual(self.rows["billing.3"][1]["note"], "не применимо по профилю 2026-12-20")

    def test_done_row_that_stopped_applying_keeps_done_and_gets_the_reason(self):
        self.assertEqual(self.rows["billing.1"][1]["note"], "не применимо по профилю 2026-12-20")

    def test_owner_edited_by_the_author_survives(self):
        self.assertEqual(self.rows["feedback.2"][1]["owner"], "backend")


if __name__ == "__main__":
    unittest.main()
