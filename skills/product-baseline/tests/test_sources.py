"""sources.md: every cited id is registered, every registered source is cited (FR-008, FR-025).

Run: pytest ~/.claude/skills/product-baseline/tests -q
"""
import datetime
import re
import unittest

from common import CHECKLIST, FACT_FILES, SOURCES, TODAY, checklist_items, md_tables, read, sections

ID = re.compile(r"[A-Z0-9]+(?:-[A-Z0-9]+)*")
COLUMNS = ["id", "author", "title", "published", "url", "read"]


def registry():
    for _, header, rows in md_tables(read(SOURCES)):
        if header == COLUMNS:
            return [(n, dict(zip(header, cells))) for n, cells in rows]
    return []


def cited():
    out = set()
    for _, _, row in checklist_items():
        out |= {s.strip() for s in row["sources"].split(",") if ":" not in s}
    for path in FACT_FILES.values():
        for _, header, rows in md_tables(read(path)):
            if "sources" in header:
                for _, cells in rows:
                    out |= {s.strip() for s in cells[header.index("sources")].split(",") if s.strip()}
    return out


class SourcesTest(unittest.TestCase):
    def test_registry_table_and_gaps_section_exist(self):
        self.assertTrue(registry(), "нет таблицы §Sources с колонками " + ", ".join(COLUMNS))
        self.assertIn("Gaps", sections(read(SOURCES)))

    def test_ids_are_unique_and_well_formed(self):
        ids = [row["id"] for _, row in registry()]
        self.assertEqual(len(ids), len(set(ids)))
        for i in ids:
            self.assertRegex(i, ID)

    def test_every_cited_id_is_registered(self):
        known = {row["id"] for _, row in registry()}
        self.assertEqual(cited() - known, set())

    def test_every_registered_source_is_cited(self):
        known = {row["id"] for _, row in registry()}
        self.assertEqual(known - cited(), set())

    def test_dates(self):
        today = datetime.date.fromisoformat(TODAY)
        for n, row in registry():
            read_on = datetime.date.fromisoformat(row["read"])
            self.assertLessEqual(read_on, today, f"sources.md:{n}")
            published = row["published"]
            self.assertTrue(published in ("—",) or published.startswith("≈")
                            or re.fullmatch(r"\d{4}(-\d{2}(-\d{2})?)?", published), f"sources.md:{n} {published}")
            self.assertTrue(row["url"].startswith(("http://", "https://", "context7 ")), f"sources.md:{n}")

    def test_note_numbers_of_the_research_are_not_ids(self):
        for _, row in registry():
            self.assertNotRegex(row["id"], r"^S\d+$")
        self.assertNotRegex(read(CHECKLIST), r"\bS\d{1,2}\b")


if __name__ == "__main__":
    unittest.main()
