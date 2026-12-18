"""Structure of references/checklist.md, the only source of /mobile-app audit items.

Run: pytest ~/.claude/skills/mobile-app/tests -q
"""
import re
import unittest

from common import CHECKLIST, SOURCES, domain_names, read, records, script, sections, tables

ITEM_COLUMNS = ["id", "check", "how", "severity", "platform", "sources"]
HOW = {"draft", "device", "code", "console", "metrics", "owner"}
PLATFORMS = {"android", "ios", "both"}
SECTIONS = ["Severity scale", "Items", "Domain items"]
# Not a source's number: ISO dates, a bracketed group holding the year, and digits glued after letters, which name
# something (launch.2, H1 do not count; spaced API 36 and a rule number like 5.1.1 do).
NOT_A_NUMBER = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|[A-Za-z][A-Za-z_-]*\.?\d+")


def item_blocks(text, section):
    """(block, rows) of every `### ` table inside one `## ` section, in file order."""
    body = sections(text)[section]
    return [(name, [dict(zip(h, r)) for h, rows in tables(b) for r in rows]) for name, b in sections(body, 3).items()]


class ChecklistTest(unittest.TestCase):
    def setUp(self):
        self.text = read(CHECKLIST)
        self.general = item_blocks(self.text, "Items")
        self.domain = item_blocks(self.text, "Domain items")
        self.items = [i for _, rows in self.general + self.domain for i in rows]
        self.sources = {r["id"]: r for r in records(sections(read(SOURCES))["Sources"])}

    def test_sections_in_order(self):
        self.assertEqual(list(sections(self.text)), SECTIONS)

    def test_every_table_has_the_item_columns(self):
        for body in (sections(self.text)["Items"], sections(self.text)["Domain items"]):
            for header, rows in tables(body):
                self.assertEqual(header, ITEM_COLUMNS)
                for row in rows:
                    self.assertEqual(len(row), len(ITEM_COLUMNS), row)

    def test_blocks_are_numbered_from_one(self):
        for name, rows in self.general + self.domain:
            with self.subTest(block=name):
                self.assertTrue(rows)
                self.assertEqual([r["id"] for r in rows], [f"{name}.{n}" for n in range(1, len(rows) + 1)])

    def test_ids_are_unique_and_blocks_are_slugs(self):
        ids = [i["id"] for i in self.items]
        self.assertEqual(len(ids), len(set(ids)))
        for name, _ in self.general + self.domain:
            self.assertRegex(name, r"^[a-z]+(-[a-z]+)*$")

    def test_fields_take_their_values(self):
        levels = "|".join(script("mobile_app_status").SEVERITIES)
        for item in self.items:
            with self.subTest(item=item["id"]):
                self.assertTrue(item["check"])
                hows = [h.strip().strip("`") for h in item["how"].split(",")]
                self.assertTrue(hows and set(hows) <= HOW, hows)
                self.assertRegex(item["severity"], rf"^({levels}) — \S")
                self.assertIn(item["platform"], PLATFORMS)

    def test_every_item_cites_registered_sources(self):
        for item in self.items:
            with self.subTest(item=item["id"]):
                ids = [s.strip() for s in item["sources"].split(",")]
                self.assertTrue(all(ids))
                self.assertEqual([s for s in ids if s not in self.sources], [])

    def test_domain_blocks_are_the_domain_files_and_general_blocks_hold_no_domain(self):
        self.assertEqual(sorted(name for name, _ in self.domain), domain_names())
        self.assertEqual([n for n, _ in self.general if n in domain_names()], [])

    def test_severity_scale_is_the_status_scale(self):
        (_, rows), = tables(sections(self.text)["Severity scale"])
        self.assertEqual([r[0] for r in rows], list(script("mobile_app_status").SEVERITIES))

    def test_numbers_from_sources_before_2020_carry_the_year_in_brackets(self):
        for item in self.items:
            text = item["check"] + "\n" + item["severity"]
            if not re.search(r"\d", NOT_A_NUMBER.sub(" ", text)):
                continue
            for sid in (s.strip() for s in item["sources"].split(",")):
                year = re.search(r"\d{4}", self.sources.get(sid, {}).get("published", ""))
                if year and int(year.group(0)) < 2020:
                    with self.subTest(item=item["id"], source=sid):
                        self.assertRegex(text, rf"\([^()]*\b{year.group(0)}\b[^()]*\)")

    def test_the_number_check_skips_dates_and_names(self):
        self.assertFalse(re.search(r"\d", NOT_A_NUMBER.sub(" ", "launch.2, 2026-11-29, H1, SDK58")))
        self.assertTrue(re.search(r"\d", NOT_A_NUMBER.sub(" ", "на 15 % медленнее")))


if __name__ == "__main__":
    unittest.main()
