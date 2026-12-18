"""Tests for audit_file.py — run: python3 -m unittest discover -s ~/.claude/skills/seo/tests -v"""
import copy
import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import audit_file  # noqa: E402

TODAY = datetime.date(2026, 10, 20)
NAME = "2026-10-20-internal-links.md"
GROUPS = ["internal-links"]

DATA = {
    "group": "internal-links",
    "date": "2026-10-20",
    "scope": [{"source": "site-crawl", "snapshot": "docs/_local/seo/site/2026-10-20-links.csv", "date": "2026-10-20",
               "note": "страниц: 84; адресов без строки: 0"}],
    "findings": [
        {"rule": "internal-links.1", "severity": "high", "evidence": "A", "page": "/tsiny/", "detail": "/old/",
         "measured": "ссылка на /old/ (404), анкор «прайс»", "action_type": "code",
         "action": "в Footer.astro заменить /old/ на /tsiny/", "sources": ["GSC-INDEXING"], "remeasure": "",
         "status": "open"},
        {"rule": "internal-links.6", "severity": "medium", "evidence": "C", "page": "/service-a/", "detail": "",
         "measured": "позиция 11.2, показов 3400", "action_type": "content", "action": "ссылка «ціни на татуювання»",
         "sources": ["BOBBINK-CASE"], "remeasure": "gsc: позиция и клики страницы, 6 недель после applied",
         "status": "applied 2026-10-20"},
    ],
    "pagerank": [{"page": "/service-a/", "before": 0.0412, "after": 0.0487, "delta": 18, "service_loses": False},
                 {"page": "/service-b/", "before": 0.0301, "after": 0.0266, "delta": -12, "service_loses": True}],
    "skipped": [{"rule": "internal-links.4", "reason": "нет стоп-листа для языка de"}],
    "sources": [{"id": "GSC-INDEXING", "title": "Page indexing report", "url": "https://support.google.com/x",
                 "read": "2026-10-16", "class": "A"},
                {"id": "BOBBINK-CASE", "title": "Post | LinkedIn", "url": "https://www.linkedin.com/x",
                 "read": "2026-10-16", "class": "C"}],
}


def checked(text, name=NAME, today=TODAY):
    a = audit_file.parse(text)
    audit_file.check(a, name, today, GROUPS)
    return [f"{line} {field} — {reason}" for line, field, reason in a.findings]


class RenderTest(unittest.TestCase):
    def test_render_parses_clean(self):
        self.assertEqual(checked(audit_file.render(DATA)), [])

    def test_render_shape(self):
        text = audit_file.render(DATA)
        self.assertTrue(text.startswith("# Audit: internal-links\n\n**Date:** 2026-10-20\n"))
        for section in ("## Scope", "## Findings", "## PageRank", "## Skipped", "## Sources"):
            self.assertIn(section, text)
        self.assertIn("| +18% |", text)
        self.assertIn("| -12% | service теряет вес |", text)
        self.assertIn("Post \\| LinkedIn", text)

    def test_empty_tables_still_parse(self):
        data = dict(DATA, findings=[], pagerank=[], skipped=[], sources=[])
        self.assertEqual(checked(audit_file.render(data)), [])

    def test_rows_are_read_back(self):
        a = audit_file.parse(audit_file.render(DATA))
        rows = a.valid_rows("Findings")
        self.assertEqual([(r.cells["rule"], r.cells["page"], r.cells["detail"], r.cells["status"]) for r in rows],
                         [("internal-links.1", "/tsiny/", "/old/", "open"),
                          ("internal-links.6", "/service-a/", "", "applied 2026-10-20")])


class SchemaTest(unittest.TestCase):
    def mutate(self, **changes):
        data = copy.deepcopy(DATA)
        for key, value in changes.items():
            data["findings"][0][key] = value
        return checked(audit_file.render(data))

    def assertReason(self, found, *parts):
        self.assertTrue(any(all(p in f for p in parts) for f in found), found)

    def test_name_and_date(self):
        self.assertReason(checked(audit_file.render(DATA), name="audit.md"), audit_file.NAME_RULE)
        self.assertReason(checked(audit_file.render(DATA), name="2026-10-19-internal-links.md"),
                          "дата не совпадает с именем")
        self.assertReason(checked(audit_file.render(DATA), name="2026-10-20-other.md"), "группа")

    def test_missing_date_line_and_title(self):
        text = audit_file.render(DATA).replace("**Date:** 2026-10-20\n", "")
        self.assertReason(checked(text), "нет строки **Date:**")
        self.assertReason(checked(text.replace("# Audit: internal-links", "# Report")), "нет заголовка")

    def test_missing_section(self):
        text = audit_file.render(DATA).replace("## Skipped", "## Skip")
        self.assertReason(checked(text), "## Skipped", "нет раздела")

    def test_vocabularies(self):
        self.assertReason(self.mutate(severity="urgent"), "severity", "не из словаря")
        self.assertReason(self.mutate(evidence="F"), "evidence", "не класс A–E")
        self.assertReason(self.mutate(action_type="manual"), "action_type", "не из словаря")
        self.assertReason(self.mutate(page="tsiny"), "page", "не путь от корня")
        self.assertEqual(self.mutate(page="https://usa.example.com/tsiny/"), [])
        self.assertReason(self.mutate(rule="external.1"), "rule", "не правило группы")
        self.assertReason(self.mutate(action=""), "action", "пусто")

    def test_sources_must_be_listed(self):
        self.assertReason(self.mutate(sources=["NOPE"]), "sources", "нет в ## Sources: NOPE")

    def test_triple_is_unique(self):
        data = copy.deepcopy(DATA)
        data["findings"].append(dict(data["findings"][0]))
        self.assertReason(checked(audit_file.render(data)), "detail", "повтор")

    def test_ids_are_consecutive(self):
        text = audit_file.render(DATA).replace("| 2 | internal-links.6", "| 5 | internal-links.6")
        self.assertReason(checked(text), "id", "не подряд")

    def test_personal_data_and_query_values(self):
        self.assertReason(self.mutate(measured="ссылка на /a/?utm_source=x"), "measured", "персональные данные или query")
        self.assertReason(self.mutate(action="написать на expert-a@example.com"), "action", "персональные данные")
        self.assertReason(self.mutate(action="позвонить +380 67 123 45 67"), "action", "персональные данные")

    def test_dated_path_in_measured_is_not_personal_data(self):
        self.assertEqual(self.mutate(measured="ссылка на /blog/2024-01-15-post/ (404), анкор «x»",
                                     detail="/blog/2024-01-15-post/"), [])

    def test_page_and_detail_are_checked_too(self):
        self.assertReason(self.mutate(page="/user/expert-a@example.com/"), "page", "персональные данные")
        self.assertReason(self.mutate(detail="/a/?utm_source=x"), "detail", "персональные данные или query")

    def test_pagerank_and_sources_rows(self):
        text = audit_file.render(DATA).replace("| +18% |", "| 18 |")
        self.assertReason(checked(text), "delta", "не процент")
        text = audit_file.render(DATA).replace("https://support.google.com/x", "http://x")
        self.assertReason(checked(text), "url", "не адрес https")


class StatusTest(unittest.TestCase):
    def status(self, value):
        data = copy.deepcopy(DATA)
        data["findings"][0]["status"] = value
        return checked(audit_file.render(data))

    def test_valid_forms(self):
        for value in ("open", "applied 2026-10-20", "rejected: дорого", "rejected: без причины"):
            self.assertEqual(self.status(value), [], value)

    def test_applied_in_the_future(self):
        self.assertTrue(any("позже сегодня" in f for f in self.status("applied 2026-10-21")))

    def test_rejected_without_reason(self):
        self.assertTrue(any("status" in f for f in self.status("rejected:")))
        self.assertTrue(any("status" in f for f in self.status("rejected")))

    def test_other_forms(self):
        for value in ("done", "applied", "applied yesterday", "Open"):
            self.assertTrue(any("status" in f for f in self.status(value)), value)


if __name__ == "__main__":
    unittest.main()
