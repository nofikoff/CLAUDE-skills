"""Structure of references/checklist.md, the only source of /landing audit items, and of references/sources.md it cites.

Run: python3 -m unittest discover -s ~/.claude/skills/landing/tests -v
Field rules: the column list at the top of the checklist itself.
"""
import datetime
import itertools
import re
import unittest

from test_landing_status import landing_status
from test_skeleton import CONTRACT, SKILL, sections

CHECKLIST = SKILL / "references" / "checklist.md"
SOURCES = SKILL / "references" / "sources.md"
SECTIONS = ("Severity scale", "Device shift", "Action types", "Items", "Owner questions")
SOURCE_COLUMNS = ["id", "source", "url", "accessed", "year"]
ITEM_COLUMNS = ["id", "check", "how", "severity", "data", "action", "viewport", "sources"]
OWNER_COLUMNS = ["id", "question", "items"]
DATA = ("heuristic", "GA4", "PSI", "owner")
VIEWPORTS = ("390", "1440", "both", "—")
# Not a source's number: the snapshot widths, ISO dates, a year already in brackets, and digits glued after letters,
# which name something (GA4, T013, owner.1, mobile-layout.6).
NOT_A_NUMBER = re.compile(r"\b(?:390|1440)\b|\b\d{4}-\d{2}-\d{2}\b|\(\d{4}\)|[A-Za-z][A-Za-z_-]*\.?\d+")


def has_number(text):
    return bool(re.search(r"\d", NOT_A_NUMBER.sub(" ", text)))


def cells(line):
    return [c.strip().strip("`") for c in line.strip().strip("|").split("|")]


def table(body):
    """(header, rows) of the first table in `body`, every row as its raw cell list."""
    lines = body.splitlines()
    start = next((i for i, l in enumerate(lines) if l.startswith("|")), None)
    if start is None:
        return [], []
    block = list(itertools.takewhile(lambda l: l.startswith("|"), lines[start:]))
    return cells(block[0]), [cells(l) for l in block[2:]]


def block_sections(text):
    """(heading, body) of every `### ` section in file order; a `## ` heading closes the open one."""
    found, body = [], None
    for line in text.splitlines():
        if line.startswith("### "):
            body = []
            found.append((line[4:].strip(), body))
        elif line.startswith("## "):
            body = None
        elif body is not None:
            body.append(line)
    return [(name, "\n".join(lines)) for name, lines in found]


class ChecklistTest(unittest.TestCase):
    def setUp(self):
        self.text = CHECKLIST.read_text(encoding="utf-8")
        self.sections = sections(self.text)
        self.sources = self.records(sections(SOURCES.read_text(encoding="utf-8"))["Sources"], SOURCE_COLUMNS)
        self.year = {s["id"]: s["year"] for s in self.sources}
        self.blocks = block_sections(self.text)
        self.items = [item for _, body in self.blocks for item in self.records(body, ITEM_COLUMNS)]
        self.owner = self.records(self.sections["Owner questions"], OWNER_COLUMNS)
        self.status = landing_status()

    def records(self, body, columns):
        header, rows = table(body)
        self.assertEqual(header, columns)
        for row in rows:
            self.assertEqual(len(row), len(columns), row)
        return [dict(zip(columns, row)) for row in rows]

    def test_sections_in_order(self):
        self.assertEqual(list(self.sections), list(SECTIONS))

    def test_header_cites_the_contract_blocks_and_audit_file(self):
        head = self.text.split("\n## ", 1)[0]
        for anchor in ("blocks", "audit-file"):
            self.assertIn(f"(contract.md#{anchor})", head)
        anchors = {h.lower().replace(" ", "-") for h in sections(CONTRACT.read_text(encoding="utf-8"))}
        for anchor in re.findall(r"\(contract\.md#([a-z-]+)\)", self.text):
            with self.subTest(anchor=anchor):
                self.assertIn(anchor, anchors)

    def test_the_bibliography_is_linked_and_not_loaded_with_the_checklist(self):
        self.assertIn("(sources.md)", self.text.split("\n## ", 1)[0])
        self.assertNotIn("https://cxl.com/", self.text)

    def test_sources_have_unique_ids_https_urls_dates_and_years(self):
        ids = [s["id"] for s in self.sources]
        self.assertEqual(len(ids), len(set(ids)))
        for s in self.sources:
            with self.subTest(source=s["id"]):
                self.assertRegex(s["id"], r"^[A-Z0-9]+(-[A-Z0-9]+)*$")
                self.assertTrue(s["source"])
                self.assertTrue(s["url"].startswith("https://"))
                self.assertRegex(s["accessed"], r"^\d{4}-\d{2}-\d{2}$")
                datetime.date.fromisoformat(s["accessed"])
                self.assertRegex(s["year"], r"^(\d{4}|—)$")

    def test_every_source_is_cited_by_an_item(self):
        cited = {sid for item in self.items for sid in item["sources"].split(", ")}
        self.assertEqual([s["id"] for s in self.sources if s["id"] not in cited], [])

    def test_item_sections_are_the_19_landing_blocks_in_audit_order(self):
        landing = [b.slug for b in self.status.BLOCKS if b.zone == "/landing"]
        self.assertEqual(len(landing), 19)
        self.assertEqual([name for name, _ in self.blocks], landing)
        self.assertEqual([name for name, _ in self.blocks if name.startswith("seo-")], [])

    def test_every_block_has_items_numbered_from_one(self):
        for name, body in self.blocks:
            with self.subTest(block=name):
                ids = [item["id"] for item in self.records(body, ITEM_COLUMNS)]
                self.assertTrue(ids)
                self.assertEqual(ids, [f"{name}.{n}" for n in range(1, len(ids) + 1)])

    def test_item_fields_take_their_values(self):
        levels = "|".join(self.status.SEVERITY_RANK)
        for item in self.items:
            with self.subTest(item=item["id"]):
                self.assertTrue(item["check"])
                self.assertTrue(item["how"])
                self.assertRegex(item["severity"], rf"^({levels}) — \S")
                self.assertIn(item["data"], DATA)
                self.assertIn(item["action"], self.status.ACTION_TYPES)
                self.assertIn(item["viewport"], VIEWPORTS)

    def test_a_hypothesis_is_always_a_test(self):
        hypotheses = [item for item in self.items if "гипотеза" in item["severity"].lower()]
        self.assertTrue(hypotheses, "the research marks booking-path.5 and section-order.3 as hypotheses")
        for item in hypotheses:
            with self.subTest(item=item["id"]):
                self.assertEqual(item["action"], "test")

    def test_item_sources_are_in_the_table(self):
        for item in self.items:
            with self.subTest(item=item["id"]):
                ids = item["sources"].split(", ")
                self.assertTrue(all(ids))
                self.assertEqual([i for i in ids if i not in self.year], [])

    def test_numbers_from_sources_before_2020_carry_the_year(self):
        for item in self.items:
            text = item["check"] + "\n" + item["severity"]
            if not has_number(text):
                continue
            for sid in item["sources"].split(", "):
                year = self.year.get(sid, "—")
                if year != "—" and int(year) < 2020:
                    with self.subTest(item=item["id"], source=sid):
                        self.assertIn(f"({year})", text)

    def test_the_number_check_skips_widths_dates_and_names(self):
        self.assertFalse(has_number("на 390 и 1440, проверено 2026-10-13 (2017): GA4, T013, owner.1, mobile-layout.6"))
        self.assertTrue(has_number("цель не меньше 1 × 1 см"))
        self.assertTrue(has_number("вероятность отказа растёт на 32 %"))

    def test_ga4_items_name_their_report(self):
        for item in self.items:
            if item["data"] == "GA4":
                with self.subTest(item=item["id"]):
                    self.assertIn("GA4: ", item["how"])

    def test_items_about_the_first_screen_read_the_window_shot(self):
        # A full-page shot reaches the model scaled down, so the first screen is judged on its own file.
        judged = [i for i in self.items if re.search(r"`(?:390|1440)`", i["how"])
                  and (i["id"].startswith("first-screen.") or re.search(r"[Пп]ерв\w+ экран", i["check"]))]
        self.assertGreater(len(judged), 5)
        for item in judged:
            with self.subTest(item=item["id"]):
                self.assertIn("(первый экран)", item["how"])

    def test_owner_questions_name_existing_items_and_cover_every_owner_item(self):
        ids = [q["id"] for q in self.owner]
        self.assertEqual(ids, [f"owner.{n}" for n in range(1, len(ids) + 1)])
        known = {item["id"] for item in self.items}
        named = set()
        for q in self.owner:
            with self.subTest(question=q["id"]):
                self.assertTrue(q["question"])
                deps = q["items"].split(", ")
                self.assertEqual([d for d in deps if d not in known], [])
                named.update(deps)
        self.assertEqual([item["id"] for item in self.items if item["data"] == "owner" and item["id"] not in named], [])

    def test_the_tel_check_result_is_recorded_with_its_date(self):
        self.assertEqual(self.text.count("ждёт T013"), 0)
        dated = [item["id"] for item in self.items if item["id"].startswith("measurement.") and "`tel:`" in item["check"]
                 and re.search(r"\d{4}-\d{2}-\d{2}", item["check"])]
        self.assertTrue(dated, "the tel: result goes into a measurement item with its date")

    def test_rule_sections_carry_the_scale_the_shift_and_the_action_types(self):
        _, levels = table(self.sections["Severity scale"])
        self.assertEqual([r[0] for r in levels], list(self.status.SEVERITY_RANK))
        self.assertIn("проекция", self.sections["Severity scale"])
        _, actions = table(self.sections["Action types"])
        self.assertEqual([r[0] for r in actions], list(self.status.ACTION_TYPES))
        shift = self.sections["Device shift"]
        for needle in ("28 дней", "100", "решение правила 2026-10-12, не норма источника", "`evidence`"):
            with self.subTest(needle=needle):
                self.assertIn(needle, shift)


class ContractExampleTest(unittest.TestCase):
    """The audit example in contract.md §Audit file cites the checklist, so it may only cite what the checklist holds."""

    def setUp(self):
        checklist = CHECKLIST.read_text(encoding="utf-8")
        self.items = {cells(l)[0]: cells(l) for _, body in block_sections(checklist) for l in body.splitlines()
                      if l.startswith("| ") and not l.startswith("| id ")}
        _, rows = table(sections(checklist)["Owner questions"])
        self.questions = {r[0]: r[2].split(", ") for r in rows}
        audit = sections(CONTRACT.read_text(encoding="utf-8"))["Audit file"]
        self.example = re.search(r"```markdown\n(.*?)\n```", audit, re.S).group(1)

    def test_findings_cite_checklist_items_and_seo_rows_go_to_investigation(self):
        header, rows = table(self.example.split("## Findings", 1)[1])
        self.assertTrue(rows)
        for row in rows:
            finding = dict(zip(header, row))
            with self.subTest(item=finding["item"]):
                self.assertIn(finding["item"], self.items)
                if finding["block"].startswith("seo-"):
                    self.assertEqual(finding["action_type"], "investigate")
                else:
                    self.assertEqual(finding["item"].split(".")[0], finding["block"])

    def test_owner_answers_and_questions_cite_checklist_questions(self):
        _, answers = table(self.example.split("## Owner answers", 1)[1])
        for row in answers:
            self.assertIn(row[0], self.questions)
        asked = re.findall(r"^- (owner\.\d+) — .*Пропущен\w*: (.+)\.$", self.example, re.M)
        self.assertTrue(asked)
        for question, skipped in asked:
            with self.subTest(question=question):
                self.assertIn(question, self.questions)
                for item in skipped.split(", "):
                    self.assertIn(item, self.questions[question])
                    self.assertEqual(self.items[item][4], "owner", "only an owner item is skipped without the answer")


if __name__ == "__main__":
    unittest.main()
