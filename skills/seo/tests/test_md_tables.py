"""Tests for md_tables.py — run: python3 -m unittest discover -s ~/.claude/skills/seo/tests -v"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import md_tables  # noqa: E402

SCHEMA = {"Alpha": ("a", "b"), "Beta": ("c",)}

CLEAN = """# Doc

## Alpha
| a | b |
|---|---|
| 1 | `x \\| y` |

text outside the table is ignored

### Not a section
## Beta
| C | Extra |
|:---|---:|
| z | e |
"""


class ParseTest(unittest.TestCase):
    def test_sections_rows_and_line_numbers(self):
        t = md_tables.parse(CLEAN, SCHEMA)
        self.assertEqual(t.findings, [])
        alpha = t.sections["Alpha"]
        self.assertEqual(alpha.heading_line, 3)
        self.assertEqual(alpha.header_line, 4)
        self.assertEqual(alpha.rows[0].line, 6)
        self.assertEqual(alpha.rows[0].cells, {"a": "1", "b": "x | y"})
        self.assertEqual(t.sections["Beta"].columns, ["c", "extra"])
        self.assertEqual([r.cells["c"] for r in t.valid_rows("Beta")], ["z"])

    def test_split_cells(self):
        self.assertEqual(md_tables.split_cells("| a | `b` | c \\| d |"), ["a", "b", "c | d"])
        self.assertEqual(md_tables.split_cells("a | b"), ["a", "b"])

    def test_missing_section(self):
        t = md_tables.parse(CLEAN.split("## Beta")[0], SCHEMA)
        self.assertIn((0, "## Beta", "нет раздела"), t.findings)
        self.assertEqual(t.valid_rows("Beta"), [])

    def test_section_without_table(self):
        t = md_tables.parse("## Alpha\n\nnothing\n## Beta\n| c |\n|---|\n", SCHEMA)
        self.assertIn((1, "## Alpha", "нет таблицы"), t.findings)

    def test_duplicate_section_first_one_read(self):
        text = CLEAN + "## Alpha\n| a | b |\n|---|---|\n| 2 | 3 |\n"
        t = md_tables.parse(text, SCHEMA)
        self.assertIn((15, "## Alpha", "повтор раздела"), t.findings)
        self.assertEqual([r.cells["a"] for r in t.valid_rows("Alpha")], ["1"])

    def test_missing_column_drops_rows(self):
        t = md_tables.parse("## Alpha\n| a |\n|---|\n| 1 |\n## Beta\n| c |\n|---|\n", SCHEMA)
        self.assertIn((2, "b", "нет колонки"), t.findings)
        self.assertEqual(t.valid_rows("Alpha"), [])

    def test_wrong_cell_count_invalidates_row(self):
        t = md_tables.parse("## Alpha\n| a | b |\n|---|---|\n| 1 |\n## Beta\n| c |\n|---|\n", SCHEMA)
        self.assertIn((4, None, "не та длина строки"), t.findings)
        self.assertEqual(t.valid_rows("Alpha"), [])


if __name__ == "__main__":
    unittest.main()
