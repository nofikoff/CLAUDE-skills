"""Files, entry point and modes of /product-baseline (FR-001, FR-002, FR-027).

Run: pytest ~/.claude/skills/product-baseline/tests -q
"""
import re
import unittest

from common import CONTRACT, MODES_DIR, NOT_IMPLEMENTED, REFS, SCRIPTS, SKILL_MD, frontmatter, md_tables, read, sections

FILES = ["SKILL.md", "references/contract.md", "references/checklist.md", "references/law.md",
         "references/vendors.md", "references/benchmarks.md", "references/sources.md",
         "references/modes/status.md", "references/modes/kickoff.md", "references/modes/research.md",
         "references/modes/audit.md", "scripts/baseline_md.py", "scripts/freshness.py", "scripts/kickoff_plan.py",
         "scripts/product_baseline_status.py"]
CONTRACT_SECTIONS = ["Layout", "Profile", "Owners", "Boundary", "Freshness", "Language"]
TRIGGERS = ("сообщить о проблеме", "обратная связь", "поддержка", "privacy policy", "terms", "cookie banner",
            "удаление и экспорт данных", "отмена подписки", "dunning", "транзакционные письма", "SPF/DKIM/DMARC",
            "security.txt", "status page", "backup", "инциденты", "админка поддержки",
            "что должно быть в приложении", "чек-лист запуска")
STUBS = ("audit",)


class SkeletonTest(unittest.TestCase):
    def setUp(self):
        self.skill = read(SKILL_MD)
        self.front = frontmatter(self.skill)
        self.description = re.search(r"^description: (.*)$", self.front, re.M).group(1)

    def test_files_exist(self):
        root = SKILL_MD.parent
        for rel in FILES:
            self.assertTrue((root / rel).is_file(), rel)

    def test_name_description_and_triggers(self):
        self.assertIn("name: product-baseline", self.front)
        self.assertLess(len(self.description), 1024)
        for t in TRIGGERS:
            self.assertIn(t, self.description)

    def test_allowed_tools_name_the_scripts(self):
        tools = re.search(r"^allowed-tools: (.*)$", self.front, re.M).group(1)
        for script in ("product_baseline_status.py", "kickoff_plan.py", "freshness.py"):
            self.assertIn(script, tools)

    def test_mode_table_matches_the_mode_files(self):
        rows = [cells for _, header, rows in md_tables(self.skill) if header[:1] == ["mode"] for _, cells in rows]
        modes = {r[0] for r in rows}
        self.assertEqual(modes, {p.stem for p in MODES_DIR.glob("*.md")})
        for r in rows:
            self.assertEqual(r[2], f"references/modes/{r[0]}.md")

    def test_stub_and_procedures(self):
        for path in MODES_DIR.glob("*.md"):
            text = read(path)
            self.assertTrue(text.startswith(f"# Mode: {path.stem}\n"), path.name)
            if path.stem in STUBS:
                self.assertIn(NOT_IMPLEMENTED, text)
                self.assertNotIn("## Procedure", text)
            else:
                self.assertIn("## Procedure", text, path.name)
                self.assertNotIn(NOT_IMPLEMENTED, text, path.name)

    def test_contract_sections_and_mode_links_resolve(self):
        contract = sections(read(CONTRACT))
        for name in CONTRACT_SECTIONS:
            self.assertIn(name, contract)
        anchors = {n.lower().replace(" ", "-") for n in contract}
        for path in MODES_DIR.glob("*.md"):
            for anchor in re.findall(r"\.\./contract\.md#([a-z-]+)", read(path)):
                self.assertIn(anchor, anchors, f"{path.name} → #{anchor}")

    def test_routing_and_hard_rules(self):
        body = sections(self.skill)
        self.assertIn("Routing", body)
        self.assertIn("Hard rules", body)
        routing = body["Routing"]
        self.assertIn("product_baseline_status.py", routing)
        self.assertIn(NOT_IMPLEMENTED, routing)
        self.assertIn("freshness.py", routing)

    def test_scripts_are_read_only(self):
        for path in SCRIPTS.glob("*.py"):
            text = read(path)
            for call in ("write_text(", ".write(", "open(", "unlink(", "mkdir("):
                self.assertNotIn(call, text, f"{path.name}: {call}")


if __name__ == "__main__":
    unittest.main()
