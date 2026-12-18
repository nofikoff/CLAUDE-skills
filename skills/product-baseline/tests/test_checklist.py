"""Grammar of checklist.md (FR-004…FR-007, FR-014, FR-015, FR-025b).

Run: pytest ~/.claude/skills/product-baseline/tests -q
"""
import re
import unittest

from common import BLOCKS, CHECKLIST, FACT_FILES, FLAGS, checklist_items, md_tables, profile_questions, read, sections

COLUMNS = ["id", "check", "applies", "stage", "severity", "owner", "how", "sources"]
STAGES = ("foundation", "launch", "growth", "retired")
OWNERS = ("backend", "client", "ops", "author")
HOW = ("code", "config", "page", "dashboard", "owner")
FLAG = re.compile(r"[a-z]+(?:-[a-z]+)*")


def applies_ok(text):
    if text == "all":
        return []
    flags = []
    for conj in text.split(", "):
        for term in conj.split("+"):
            flag = term[1:] if term.startswith("!") else term
            if not FLAG.fullmatch(flag) or flag == "all":
                return None
            flags.append(flag)
    return flags


def fact_ids():
    out = set()
    for name, path in FACT_FILES.items():
        for _, header, rows in md_tables(read(path)):
            if "id" in header:
                out |= {f"{name}:{cells[header.index('id')]}" for _, cells in rows}
    return out


class ChecklistTest(unittest.TestCase):
    def setUp(self):
        self.text = read(CHECKLIST)
        self.items = checklist_items(self.text)

    def test_item_tables_carry_the_columns_in_order(self):
        for heading, header, _ in md_tables(self.text):
            if header[:1] == ["id"] and "applies" in header:
                self.assertEqual(header, COLUMNS, heading)

    def test_exactly_the_fifteen_blocks_in_product_life_order(self):
        blocks = []
        for block, _, _ in self.items:
            if not blocks or blocks[-1] != block:
                blocks.append(block)
        self.assertEqual(tuple(blocks), BLOCKS)

    def test_ids_are_block_and_consecutive_number(self):
        for block in BLOCKS:
            ids = [row["id"] for b, _, row in self.items if b == block]
            self.assertEqual(ids, [f"{block}.{n}" for n in range(1, len(ids) + 1)], block)
            self.assertTrue(ids, f"{block}: пустой блок")

    def test_stage_severity_owner_how(self):
        for _, n, row in self.items:
            where = f"checklist.md:{n}"
            self.assertIn(row["stage"], STAGES, where)
            self.assertRegex(row["severity"], r"^(high|medium|low) — \S", where)
            owner = row["owner"]
            self.assertTrue(owner in OWNERS or owner.startswith(("/mobile-app ", "/landing ")), where)
            for how in row["how"].split(", "):
                self.assertIn(how, HOW, where)
            self.assertTrue(row["check"].strip(), where)

    def test_applies_uses_only_profile_flags(self):
        for _, n, row in self.items:
            flags = applies_ok(row["applies"])
            self.assertIsNotNone(flags, f"checklist.md:{n} applies «{row['applies']}»")
            for flag in flags:
                self.assertIn(flag, FLAGS, f"checklist.md:{n}")

    def test_profile_questions_are_the_eighteen_flags_each_once_with_a_yes_meaning(self):
        questions = profile_questions(self.text)
        self.assertEqual(tuple(q["flag"] for q in questions), FLAGS)
        for q in questions:
            self.assertTrue(q["question"].strip().endswith("?"), q["flag"])
            self.assertTrue(q["yes means"].strip(), q["flag"])

    def test_every_profile_flag_is_used_by_an_item(self):
        used = {f for _, _, row in self.items for f in (applies_ok(row["applies"]) or [])}
        self.assertEqual(set(FLAGS) - used, set())

    def test_fact_references_point_at_existing_facts(self):
        known = fact_ids()
        for _, n, row in self.items:
            refs = [s.strip() for s in row["sources"].split(",")]
            self.assertTrue([r for r in refs if ":" not in r], f"checklist.md:{n}: нет id источника")
            for ref in refs:
                if ref.startswith(("law:", "vendors:", "benchmarks:")):
                    self.assertIn(ref, known, f"checklist.md:{n}")

    def test_interpretation_items_are_owned_by_the_author(self):
        for _, n, row in self.items:
            if "толкование, не цитата" in row["check"]:
                self.assertEqual(row["owner"], "author", f"checklist.md:{n}")

    def test_report_a_problem_is_the_first_feedback_item(self):
        first = next(row for b, _, row in self.items if b == "feedback")
        self.assertEqual(first["id"], "feedback.1")
        self.assertIn("Сообщить о проблеме", first["check"])
        self.assertEqual((first["applies"], first["stage"]), ("all", "foundation"))

    def test_sections_describing_the_columns_exist(self):
        for name in ("Profile questions", "Severity scale", "Owners", "How", "Stages", "Items"):
            self.assertIn(name, sections(self.text))
        self.assertIn("не юридическая консультация", self.text)


if __name__ == "__main__":
    unittest.main()
