"""Tests for catalog.py — run: python3 -m unittest discover -s ~/.claude/skills/seo/tests -v"""
import datetime
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "scripts"))
import catalog  # noqa: E402

TODAY = datetime.date(2026, 10, 16)
NOTE = "research/2026-10-16-case.md"

RULES_HEAD = ("| id | group | check | measure | threshold | impact | evidence | sources | action | remeasure |\n"
              "|---|---|---|---|---|---|---|---|---|---|\n")
RULE_A = "| internal-links.1 | internal-links | ссылка на 4xx | broken_links | — | high | A | DOC | заменить адрес | |"
RULE_C = ("| internal-links.2 | internal-links | позиции 8–15 | striking | STRIKING_MIN_IMPRESSIONS | high | C | CASE | "
          "ссылка из донора | gsc: позиция, 6 недель |")
STOP_HEAD = "| lang | anchor | source |\n|---|---|---|\n"
STOP = "| en | read more | DOC |"
SOURCES_HEAD = ("| id | author | title | published | url | read | class | supports | note |\n"
                "|---|---|---|---|---|---|---|---|---|\n")
DOC = f"| DOC | Google | Links | 2025-12-10 | https://developers.google.com/x | 2026-10-16 | A | ссылки | {NOTE} |"
CASE = f"| CASE | Bobbink | Post | 2026-09 | https://www.linkedin.com/x | 2026-10-16 | C | кейс | {NOTE} |"


def checklist(rules=(RULE_A, RULE_C), stops=(STOP,)):
    return ("# Checklist\n\n## Rules\n" + RULES_HEAD + "\n".join(rules) + "\n\n## Anchor stop-list\n" + STOP_HEAD
            + "\n".join(stops) + "\n")


def sources(rows=(DOC, CASE)):
    return "# Sources\n\n## Sources\n" + SOURCES_HEAD + "\n".join(rows) + "\n"


class Fixture(unittest.TestCase):
    def build(self, checklist_text=None, sources_text=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ref = Path(tmp.name) / "references"
        (ref / "research").mkdir(parents=True)
        (ref / NOTE).write_text("# Note\n", encoding="utf-8")
        (ref / "checklist.md").write_text(checklist_text or checklist(), encoding="utf-8")
        (ref / "sources.md").write_text(sources_text or sources(), encoding="utf-8")
        cat = catalog.load(Path(tmp.name))
        catalog.check(cat, TODAY)
        return cat

    def reasons(self, cat):
        return [catalog.format_finding(f) for f in cat.findings]

    def assertFinding(self, cat, *parts):
        lines = self.reasons(cat)
        self.assertTrue(any(all(p in line for p in parts) for line in lines), lines)


class WorkingCatalogTest(unittest.TestCase):
    def test_the_shipped_catalog_is_clean(self):
        cat = catalog.load(SKILL)
        catalog.check(cat, datetime.date.today())
        self.assertEqual([catalog.format_finding(f) for f in cat.findings], [])

    def test_shipped_groups(self):
        self.assertEqual(catalog.groups(catalog.load(SKILL)), ["internal-links", "link-preview"])

    def test_shipped_rules_are_the_seven(self):
        ids = [r.cells["id"] for r in catalog.rules(catalog.load(SKILL), "internal-links")]
        self.assertEqual(ids, [f"internal-links.{n}" for n in range(1, 8)])

    def test_link_preview_rules_and_their_severity(self):
        cat = catalog.load(SKILL)
        got = [(r.cells["id"], catalog.severity(r, cat.sources)) for r in catalog.rules(cat, "link-preview")]
        self.assertEqual(got, [("link-preview.1", "high"), ("link-preview.2", "high"), ("link-preview.3", "medium")])


class CleanFixtureTest(Fixture):
    def test_clean(self):
        self.assertEqual(self.reasons(self.build()), [])


class RuleFindingsTest(Fixture):
    def test_unknown_source(self):
        cat = self.build(checklist(rules=(RULE_A.replace("| DOC |", "| NOPE |"), RULE_C)))
        self.assertFinding(cat, "references/checklist.md:", "internal-links.1", "sources", "нет источника NOPE")

    def test_class_differs_from_strongest_source(self):
        cat = self.build(checklist(rules=(RULE_A, RULE_C.replace("| C | CASE |", "| A | CASE |"))))
        self.assertFinding(cat, "internal-links.2", "evidence", "класс A, источники дают C")

    def test_strongest_source_sets_the_class(self):
        cat = self.build(checklist(rules=(RULE_A, RULE_C.replace("| C | CASE |", "| A | CASE, DOC |"))))
        self.assertEqual(self.reasons(cat), [])

    def test_weak_class_needs_remeasure(self):
        cat = self.build(checklist(rules=(RULE_A, RULE_C.replace("gsc: позиция, 6 недель", ""))))
        self.assertFinding(cat, "internal-links.2", "remeasure", "нет remeasure у класса C")

    def test_measure_without_function(self):
        cat = self.build(checklist(rules=(RULE_A.replace("broken_links", "magic"), RULE_C)))
        self.assertFinding(cat, "internal-links.1", "measure", "нет функции замера magic")

    def test_unknown_threshold(self):
        cat = self.build(checklist(rules=(RULE_A, RULE_C.replace("STRIKING_MIN_IMPRESSIONS", "MAGIC"))))
        self.assertFinding(cat, "internal-links.2", "threshold", "нет константы MAGIC")

    def test_repeated_id(self):
        cat = self.build(checklist(rules=(RULE_A, RULE_A, RULE_C)))
        self.assertFinding(cat, "internal-links.1", "id", "повтор")

    def test_gap_in_numbering(self):
        cat = self.build(checklist(rules=(RULE_A, RULE_C.replace("internal-links.2 ", "internal-links.3 "))))
        self.assertFinding(cat, "internal-links.3", "id", "номер не подряд")

    def test_no_supporting_source_for_a_strong_class(self):
        cat = self.build(checklist(rules=(RULE_A.replace("| DOC |", "| |"), RULE_C)))
        self.assertFinding(cat, "internal-links.1", "sources", "нет поддерживающего источника")

    def test_only_contra_sources_mean_class_e(self):
        rule = RULE_A.replace("| A | DOC |", "| E | !DOC |").replace("| |", "| gsc: клики, 8 недель |")
        self.assertEqual(self.reasons(self.build(checklist(rules=(rule, RULE_C)))), [])

    def test_unknown_group(self):
        cat = self.build(checklist(rules=(RULE_A.replace("| internal-links | ссылка", "| other | ссылка"), RULE_C)))
        self.assertFinding(cat, "internal-links.1", "group", "не из словаря групп")

    def test_bad_vocabularies(self):
        cat = self.build(checklist(rules=(RULE_A.replace("| high | A |", "| huge | F |"), RULE_C)))
        self.assertFinding(cat, "internal-links.1", "impact", "не из словаря impact")
        self.assertFinding(cat, "internal-links.1", "evidence", "не класс A–E")


class StopListFindingsTest(Fixture):
    def test_repeated_anchor_after_case_folding(self):
        cat = self.build(checklist(stops=(STOP, "| en | Read More | DOC |")))
        self.assertFinding(cat, "en «read more»", "anchor", "повтор")

    def test_unknown_source_and_skill(self):
        cat = self.build(checklist(stops=(STOP, "| uk | тут | skill |", "| ru | здесь | NOPE |")))
        self.assertEqual([r for r in self.reasons(cat) if "здесь" not in r], [])
        self.assertFinding(cat, "ru «здесь»", "source", "нет источника NOPE")

    def test_bad_language(self):
        cat = self.build(checklist(stops=("| english | read more | DOC |",)))
        self.assertFinding(cat, "lang", "не код ISO 639-1")

    def test_stop_list_by_language(self):
        cat = self.build(checklist(stops=(STOP, "| uk | Читати  далі | skill |")))
        self.assertEqual(catalog.stop_list(cat), {"en": {"read more"}, "uk": {"читати далі"}})


class SourceFindingsTest(Fixture):
    def test_source_rules(self):
        bad = ("| bad id | X | T | someday | http://x | 2027-01-01 | E | s | research/none.md |")
        cat = self.build(sources_text=sources((DOC, CASE, bad)))
        for field, reason in (("id", "не id источника"), ("published", "не дата публикации"),
                              ("url", "не адрес https"), ("read", "дата чтения в будущем"),
                              ("class", "не класс A–D"), ("note", "нет заметки research/none.md")):
            self.assertFinding(cat, "references/sources.md:", field, reason)

    def test_repeated_source(self):
        self.assertFinding(self.build(sources_text=sources((DOC, DOC, CASE))), "DOC", "id", "повтор")

    def test_empty_field(self):
        self.assertFinding(self.build(sources_text=sources((DOC, CASE.replace("| кейс |", "| |")))),
                           "CASE", "supports", "пусто")


class CeilingTest(Fixture):
    def rule(self, evidence, sources_cell, impact="high"):
        cat = self.build()
        return catalog.Rule({"id": "internal-links.9", "impact": impact, "evidence": evidence,
                             "sources": sources_cell}), cat

    def test_ceiling_by_class(self):
        for evidence, expected in (("A", "high"), ("B", "high"), ("C", "medium"), ("D", "low"), ("E", "low")):
            rule, cat = self.rule(evidence, "CASE")
            self.assertEqual(catalog.ceiling(rule, cat.sources), expected, evidence)

    def test_contra_a_drops_to_low(self):
        rule, cat = self.rule("A", "DOC, !DOC")
        self.assertEqual(catalog.ceiling(rule, cat.sources), "low")

    def test_severity_is_the_lower_of_impact_and_ceiling(self):
        rule, cat = self.rule("C", "CASE", impact="high")
        self.assertEqual(catalog.severity(rule, cat.sources), "medium")
        rule, cat = self.rule("A", "DOC", impact="low")
        self.assertEqual(catalog.severity(rule, cat.sources), "low")


if __name__ == "__main__":
    unittest.main()
