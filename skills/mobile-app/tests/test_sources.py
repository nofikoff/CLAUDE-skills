"""references/sources.md: every source id cited by checklist, patterns, store, stack and domains is registered, and
every registered source is cited.

Run: pytest ~/.claude/skills/mobile-app/tests -q
"""
import datetime
import re
import unittest

from common import CHECKLIST, DOMAINS, PATTERNS, SOURCES, STACK, STORE, read, records, sections, tables

COLUMNS = ["id", "author", "title", "published", "url", "read"]
BRACKET_IDS = re.compile(r"\[([A-Z0-9][A-Z0-9-]*(?:, [A-Z0-9][A-Z0-9-]*)*)\](?!\()")


def strip_code(text):
    return re.sub(r"`[^`]*`", "", re.sub(r"```.*?```", "", text, flags=re.S))


def cited():
    """source id -> files citing it: `sources` columns of every table, plus `[ID]` in patterns and domains prose."""
    found = {}
    files = [CHECKLIST, STORE, STACK, PATTERNS] + sorted(DOMAINS.glob("*.md"))
    for path in files:
        text = read(path)
        for row in records(text):
            for col in ("sources", "источник"):
                for sid in (row.get(col) or "").split(","):
                    if sid.strip():
                        found.setdefault(sid.strip(), set()).add(path.name)
        if path in (CHECKLIST, STORE, STACK):
            continue
        for group in BRACKET_IDS.findall(strip_code(text)):
            for sid in group.split(", "):
                found.setdefault(sid, set()).add(path.name)
    return found


class SourcesTest(unittest.TestCase):
    def setUp(self):
        body = sections(read(SOURCES))["Sources"]
        self.rows = records(body)
        self.ids = [r["id"] for r in self.rows]
        self.cited = cited()

    def test_the_table_has_its_columns(self):
        (header, _), = tables(sections(read(SOURCES))["Sources"])
        self.assertEqual(header, COLUMNS)

    def test_rows_take_their_values(self):
        self.assertEqual(len(self.ids), len(set(self.ids)))
        for r in self.rows:
            with self.subTest(source=r["id"]):
                self.assertRegex(r["id"], r"^[A-Z0-9]+(-[A-Z0-9]+)*$")
                self.assertTrue(r["author"] and r["title"])
                self.assertRegex(r["published"], r"^(\d{4}(-\d{2}(-\d{2})?)?|≈\d{4}|—)$")
                self.assertRegex(r["url"], r"^(https://\S+|context7 /\S+)$")
                datetime.date.fromisoformat(r["read"])

    def test_every_cited_id_is_registered(self):
        self.assertEqual({sid: sorted(f) for sid, f in self.cited.items() if sid not in self.ids}, {})

    def test_every_registered_source_is_cited(self):
        self.assertEqual([sid for sid in self.ids if sid not in self.cited], [])

    def test_the_citation_scan_reads_brackets_and_skips_links_and_code(self):
        text = "a [HIG-TABS] b [AND-16, M3-NAVBAR] c [text](x.md) d `[NOT-ME]` e [b](https://x)"
        self.assertEqual(BRACKET_IDS.findall(strip_code(text)), ["HIG-TABS", "AND-16, M3-NAVBAR"])

    def test_gaps_section_exists(self):
        self.assertIn("Gaps", sections(read(SOURCES)))


if __name__ == "__main__":
    unittest.main()
