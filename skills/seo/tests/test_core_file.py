"""Tests for core_file.py — run: python3 -m unittest discover -s ~/.claude/skills/seo/tests -v"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import core_file  # noqa: E402

HEADER = "query,lang,geo,cluster,intent,volume,volume_source,volume_date,target_url\n"


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def read(self, content):
        p = self.root / "docs/seo/core.csv"
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            p.write_bytes(content)
        else:
            p.write_text(content, encoding="utf-8")
        return core_file.read(self.root)


class StateTest(Base):
    def test_states(self):
        self.assertEqual(core_file.read(self.root).state, "absent")
        self.assertEqual(self.read(HEADER).state, "header_only")
        self.assertEqual(self.read(HEADER + "q,uk,kyiv,a,,unknown,,,\n").state, "rows")
        core = self.read("query,lang\nq,uk\n")
        self.assertEqual(core.state, "no_column")
        self.assertIn((0, "geo", "нет колонки"), core.findings)
        core = self.read((HEADER + "ремонт,ru,kyiv,a,,unknown,,,\n").encode("cp1251"))
        self.assertEqual(core.state, "unreadable")
        self.assertIn((0, None, "нечитаем: не UTF-8"), core.findings)


class RowTest(Base):
    def test_previous_rules_kept_with_line_numbers(self):
        core = self.read(HEADER + "q1,ru,kyiv,roofing,,320,,2026-09-30,\n" + ",ukr,Kyiv-X,Bad Cluster,,~5,,,\n")
        for f in ((2, "volume_source", "нет источника у числа"), (3, "query", "пусто"),
                  (3, "lang", "не код ISO 639-1"), (3, "geo", "не slug географии"),
                  (3, "cluster", "не slug"), (3, "volume", "не число и не unknown")):
            self.assertIn(f, core.findings)

    def test_intent_vocabulary(self):
        rows = "".join(f"q,uk,kyiv,c{i},{v},unknown,,,\n" for i, v in enumerate(
            ("informational", "commercial", "transactional", "navigational", "")))
        self.assertEqual(self.read(HEADER + rows).findings, [])
        core = self.read(HEADER + "q,uk,kyiv,a,Informational,unknown,,,\n")
        self.assertIn((2, "intent", "не из словаря intent"), core.findings)


class PairsTest(Base):
    def test_pairs_volumes_and_intents_from_valid_rows_only(self):
        core = self.read(HEADER
                         + "q1,uk,kyiv,a,informational,100,gsc,2026-10-01,\n"
                         + "q2,uk,kyiv,a,informational,50,gsc,2026-10-01,\n"
                         + "q3,ru,kyiv,a,,unknown,,,\n"
                         + "q4,uk,kyiv,b,commercial,unknown,,,\n"
                         + "q5,uk,kyiv,c,bogus,10,gsc,2026-10-01,\n")
        self.assertEqual(core.pairs, {("a", "uk"): 150, ("a", "ru"): None, ("b", "uk"): None})
        self.assertEqual(core.intents[("a", "uk")], {"informational"})
        self.assertEqual(core.intents[("a", "ru")], {""})
        self.assertEqual(core.clusters, ["a", "b", "c"])
        self.assertEqual(core.rows, 5)


class OptionalColumnTest(Base):
    """`volume_range` is not required in the header (the contract names it optional), and the draft checks read it."""

    WITH_RANGE = HEADER.rstrip("\n") + ",volume_range\n"

    def test_value_of_the_column_is_kept_in_records(self):
        core = self.read(self.WITH_RANGE + "q1,uk,kyiv,a,,unknown,,,,10–100\nq2,uk,kyiv,a,,unknown,,,, \n")
        self.assertEqual(core.findings, [])
        self.assertEqual([r["volume_range"] for _, r in core.records], ["10–100", ""])

    def test_without_the_column_records_have_no_such_key(self):
        core = self.read(HEADER + "q1,uk,kyiv,a,,unknown,,,\n")
        self.assertNotIn("volume_range", core.records[0][1])

    def test_the_column_adds_no_finding_and_changes_no_rule(self):
        text = "q1,uk,kyiv,a,,320,,2026-09-30,,100–1K\n"
        plain, ranged = self.read(HEADER + text.rsplit(",", 1)[0] + "\n"), self.read(self.WITH_RANGE + text)
        self.assertEqual(ranged.findings, plain.findings)
        self.assertEqual((ranged.state, ranged.pairs), (plain.state, plain.pairs))
        self.assertEqual(core_file.COLUMNS, tuple(HEADER.rstrip("\n").split(",")))

    def test_parse_of_a_text_keeps_it_too(self):
        core = core_file.parse(self.WITH_RANGE + "q1,uk,kyiv,a,,unknown,,,,10–100\n")
        self.assertEqual(core.records[0][1]["volume_range"], "10–100")


class ParseTextTest(Base):
    def test_parse_applies_the_rules_of_read(self):
        text = HEADER + "q1,uk,kyiv,a,informational,100,gsc,2026-10-01,\n" + ",ukr,kyiv,a,,unknown,,,\n"
        from_file, from_text = self.read(text), core_file.parse(text)
        self.assertEqual(from_text.findings, from_file.findings)
        self.assertEqual((from_text.state, from_text.rows, from_text.pairs), (from_file.state, from_file.rows, from_file.pairs))

    def test_parse_states_and_records(self):
        self.assertEqual(core_file.parse("").state, "no_column")
        self.assertEqual(core_file.parse("﻿" + HEADER).state, "header_only")
        core = core_file.parse(HEADER + " q1 ,uk,kyiv,a,,unknown,,,\nq2,uk,kyiv,b,,unknown,,,\n")
        self.assertEqual([(line, r["query"], r["cluster"]) for line, r in core.records], [(2, "q1", "a"), (3, "q2", "b")])


if __name__ == "__main__":
    unittest.main()
