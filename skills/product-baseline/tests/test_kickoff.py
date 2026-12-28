"""kickoff_plan.py: selection by profile (SC-001), merge with an existing plan (SC-002a), the Subglish case (SC-007).

Run: pytest ~/.claude/skills/product-baseline/tests -q
"""
import tempfile
import unittest
from pathlib import Path

from common import FIX_REFS, FIXTURES, TODAY, checklist_items, holds, md_tables, read, run

PROFILES = FIXTURES / "profiles"


def plan_of(*rows):
    """Plan text with (id, status, note) rows in one section; the first row is line 10."""
    head = ["# Product baseline plan", "", "**Profile:** [profile.md](profile.md) · 2026-12-06",
            "**Checklist:** ~/.claude/skills/product-baseline/references/checklist.md", "", "## foundation", "",
            "| id | check | owner | status | note |", "|---|---|---|---|---|"]
    return "\n".join(head + [f"| {pid} | x | client | {status} | {note} |" for pid, status, note in rows]) + "\n"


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


class NotesTest(unittest.TestCase):
    """The author's part of a note survives every merge; the script replaces only the notes it writes itself."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.plan = Path(tmp.name) / "plan.md"

    def merge(self, plan, profile="full.md", today=TODAY, *extra):
        self.plan.write_text(plan, encoding="utf-8")
        out = run("kickoff_plan.py", "--profile", PROFILES / profile, "--plan", self.plan, "--refs", FIX_REFS,
                  "--today", today, *extra)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out

    def notes(self, out):
        return {pid: row["note"] for pid, (_, row) in plan_rows(out.stdout).items()}

    def test_author_note_survives_on_planned_done_and_na_rows(self):
        notes = self.notes(self.merge(plan_of(("feedback.1", "done", "сделано; см. ADR"),
                                              ("feedback.2", "planned", "отложено: [техдолг](../t.md); до мая"),
                                              ("billing.1", "n/a", "не продаём в ЕС"))))
        self.assertEqual(notes["feedback.1"], "сделано; см. ADR")
        self.assertEqual(notes["feedback.2"], "отложено: [техдолг](../t.md); до мая")
        self.assertEqual(notes["billing.1"], "не продаём в ЕС")

    def test_own_notes_are_replaced_and_not_duplicated(self):
        old = plan_of(("billing.1", "planned", "факт устарел: law.md:eu-withdrawal, checked 2025-01-01; ждёт юриста"),
                      ("billing.3", "planned", "условие не выяснено: micro, paid; отложено"))
        notes = self.notes(self.merge(old, today="2027-07-01"))
        self.assertEqual(notes["billing.1"], "факт устарел: law.md:eu-withdrawal, checked 2026-12-06; ждёт юриста")
        self.assertEqual(notes["billing.3"], "условие не выяснено: micro; отложено")
        self.assertEqual(self.notes(self.merge(old))["billing.1"], "ждёт юриста")  # the fact is fresh again

    def test_row_that_stopped_applying_keeps_the_author_note_beside_the_reason(self):
        old = plan_of(("billing.1", "done", "кнопка в кабинете"),
                      ("billing.3", "planned", "условие не выяснено: micro; отложено"))
        rows = plan_rows(self.merge(old, "rekickoff.md").stdout)
        self.assertEqual((rows["billing.3"][1]["status"], rows["billing.3"][1]["note"]),
                         ("n/a", "отложено; не применимо по профилю 2026-12-20"))
        self.assertEqual((rows["billing.1"][1]["status"], rows["billing.1"][1]["note"]),
                         ("done", "кнопка в кабинете; не применимо по профилю 2026-12-20"))

    def test_first_not_applicable_date_is_kept(self):
        old = plan_of(("billing.1", "done", "не применимо по профилю 2026-12-10"),
                      ("billing.3", "n/a", "отложено; не применимо по профилю 2026-12-10"))
        notes = self.notes(self.merge(old, "rekickoff.md"))
        self.assertEqual(notes["billing.1"], "не применимо по профилю 2026-12-10")
        self.assertEqual(notes["billing.3"], "отложено; не применимо по профилю 2026-12-10")

    def test_a_second_merge_changes_nothing(self):
        old = plan_of(("feedback.1", "done", "сделано"), ("feedback.2", "planned", "a \\| b"),
                      ("billing.1", "planned", "ждёт юриста"), ("billing.3", "planned", "отложено"))
        off = ("--off", "2026-12-27", "feedback.2", "форму не делаем")
        for profile in ("full.md", "rekickoff.md"):
            first = self.merge(old, profile, "2027-07-01", *off).stdout
            second = self.merge(first.split("\n---\n")[0] + "\n", profile, "2027-07-01", *off).stdout
            self.assertEqual(first, second, profile)

    def test_unreadable_plan_row_is_reported(self):
        out = self.merge(plan_of(("feedback.1", "done", "голый | в примечании")))
        self.assertIn("план: plan.md:10 — не та длина строки", out.stderr)


class OffTest(unittest.TestCase):
    """--off: items a standing decision of the author switches off go to the plan as n/a."""

    OFF = ("--off", "2026-12-27", "feedback.1,billing.1,billing.3", "в своих продуктах не делаем")
    REASON = "решение автора 2026-12-27: в своих продуктах не делаем"

    def kickoff(self, *args, profile="full.md"):
        return run("kickoff_plan.py", "--profile", PROFILES / profile, "--refs", FIX_REFS, "--today", TODAY, *args)

    def test_new_rows_are_na_with_the_reason_and_the_rest_stay_planned(self):
        out = self.kickoff(*self.OFF)
        self.assertEqual(out.returncode, 0, out.stderr)
        rows = plan_rows(out.stdout)
        for pid in ("feedback.1", "billing.1", "billing.3"):
            self.assertEqual((rows[pid][1]["status"], rows[pid][1]["note"]), ("n/a", self.REASON), pid)
        self.assertEqual(rows["feedback.2"][1]["status"], "planned")
        self.assertIn("условие не выяснено: 0", out.stdout)  # billing.3 is closed, not unresolved

    def test_item_out_of_the_profile_is_not_added(self):
        self.assertNotIn("billing.1", plan_rows(self.kickoff(*self.OFF, profile="rekickoff.md").stdout))

    def test_planned_row_becomes_na_and_done_and_na_rows_stay(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan = Path(tmp) / "plan.md"
            plan.write_text(plan_of(("feedback.1", "done", "сделано"), ("billing.1", "n/a", "своя причина"),
                                    ("billing.3", "planned", "условие не выяснено: micro; отложено")),
                            encoding="utf-8")
            rows = plan_rows(self.kickoff("--plan", plan, *self.OFF).stdout)
        got = {pid: (row["status"], row["note"]) for pid, (_, row) in rows.items()}
        self.assertEqual(got["feedback.1"], ("done", "сделано"))
        self.assertEqual(got["billing.1"], ("n/a", "своя причина"))
        self.assertEqual(got["billing.3"], ("n/a", "отложено; " + self.REASON))

    def test_two_decisions(self):
        rows = plan_rows(self.kickoff("--off", "2026-12-27", "feedback.1", "первое", "--off", "2026-12-28",
                                      "feedback.2", "второе").stdout)
        self.assertEqual(rows["feedback.1"][1]["note"], "решение автора 2026-12-27: первое")
        self.assertEqual(rows["feedback.2"][1]["note"], "решение автора 2026-12-28: второе")

    def test_bad_values_are_usage_errors(self):
        for off, message in ((("2026-13-01", "feedback.1", "x"), "не дата YYYY-MM-DD: 2026-13-01"),
                             (("2026-12-27", "feedback.1,feedback.99", "x"), "feedback.99"),
                             (("2026-12-27", "billing.2", "x"), "billing.2"),  # retired
                             (("2026-12-27", "feedback.1", " "), "нет причины")):
            out = self.kickoff("--off", *off)
            self.assertEqual((out.returncode, out.stdout), (2, ""), off)
            self.assertIn(message, out.stderr)

    def test_status_reads_the_rows_as_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            docs = Path(tmp) / "docs" / "product-baseline"
            docs.mkdir(parents=True)
            (docs / "profile.md").write_text(read(PROFILES / "full.md"), encoding="utf-8")
            (docs / "plan.md").write_text(self.kickoff(*self.OFF).stdout.split("\n---\n")[0], encoding="utf-8")
            out = run("product_baseline_status.py", "--root", tmp, "--refs", FIX_REFS, "--today", TODAY).stdout
        self.assertIn("  foundation: n/a 2\n  launch: planned 1, n/a 1\n", out)
        self.assertNotIn("Нарушения", out)


if __name__ == "__main__":
    unittest.main()
