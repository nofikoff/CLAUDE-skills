"""Tests for techdebt_header.py — run: python3 -m unittest discover -s ~/.claude/skills/docs-for-agents/tests -v"""
import importlib.util
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "techdebt_header.py"

spec = importlib.util.spec_from_file_location("techdebt_header", SCRIPT)
th = importlib.util.module_from_spec(spec)
spec.loader.exec_module(th)


def closes(value):
    return th.parse_closes(th.labels([f"- **Closes when:** {value}"], 1).get("Closes when", []))


class ParseClosesTest(unittest.TestCase):
    def test_the_four_kinds(self):
        cases = {
            "after: specs/012-x": ("after", "specs/012-x", ""),
            "event: token rotated — `git log -1 -- .env`": ("event", "token rotated", "git log -1 -- .env"),
            "measure: share ≥ 80 % — `test 9 -ge 8`": ("measure", "share ≥ 80 %", "test 9 -ge 8"),
            "decision: business": ("decision", "business", ""),
        }
        for value, want in cases.items():
            with self.subTest(value):
                found, problems = closes(value)
                self.assertEqual(problems, [])
                self.assertEqual((found.kind, found.value, found.command), want)

    def test_a_line_that_is_not_a_condition_is_reported_with_its_file_line(self):
        for value in ("когда-нибудь", "when: someday", "after: ADR-012", "event: no command", "decision:"):
            with self.subTest(value):
                found, problems = th.parse_closes([(7, value)])
                self.assertIsNone(found)
                self.assertEqual([(p["field"], p["line"]) for p in problems], [("Closes when", 7)])

    def test_an_empty_value_is_not_a_condition(self):
        found, problems = closes("")
        self.assertIsNone(found)
        self.assertEqual(len(problems), 1)

    def test_a_second_line_is_reported_on_its_own_line(self):
        found, problems = th.parse_closes([(5, "decision: us"), (6, "decision: them")])
        self.assertIsNone(found)
        self.assertEqual([p["line"] for p in problems], [6])

    def test_no_line_is_no_problem(self):
        self.assertEqual(th.parse_closes([]), (None, []))


class EntriesTest(unittest.TestCase):
    def split(self, text):
        return th.entries(text.split("\n"))

    def test_a_per_item_file_is_one_entry_up_to_its_first_section(self):
        (entry,) = self.split("# T\n\n- **Closes when:** decision: x\n\n## Context\n\n- **Closes when:** prose\n")
        self.assertEqual((entry.first_line, entry.heading, len(entry.lines)), (1, None, 4))
        self.assertEqual(th.labels(entry.lines, entry.first_line)["Closes when"], [(3, "decision: x")])

    def test_a_living_log_gives_one_entry_per_item_under_open(self):
        items = self.split("# L\n\n## Open\n\n### One\n\n- **Closes when:** decision: x\n\n### Two\n\ntext\n\n"
                           "## Closed\n\n### Old\n\n- **Closes when:** broken\n")
        self.assertEqual([(e.heading, e.heading_line, e.first_line) for e in items],
                         [("### One", 5, 6), ("### Two", 9, 10)])

    def test_a_section_that_only_starts_with_open_or_closed_is_not_a_log(self):
        for heading in ("## Open questions", "## Closed by the 2026-10 review", "## Opened"):
            with self.subTest(heading):
                text = f"# T\n\n- **Closes when:** decision: x\n\n{heading}\n\n### Sub\n\ntext\n"
                self.assertFalse(th.is_living_log(text.split("\n")))
                (entry,) = self.split(text)
                self.assertIsNone(entry.heading)

    def test_open_and_closed_in_both_languages_make_a_log(self):
        for heading in ("## Open", "## Closed", "## open", "## Открытые", "## Закрыто"):
            with self.subTest(heading):
                self.assertTrue(th.is_living_log(f"# L\n\n{heading}\n".split("\n")))


if __name__ == "__main__":
    unittest.main()
