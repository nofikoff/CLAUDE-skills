"""The /mobile-app entry point, its mode files, the contract they cite and the aso stub.

Run: pytest ~/.claude/skills/mobile-app/tests -q
"""
import re
import unittest
from pathlib import Path

from common import (CHECKLIST, CONTRACT, LANDING, MODES_DIR, NOT_IMPLEMENTED, SKILL, SKILL_MD, frontmatter,
                    heading_anchors, read, script, sections, tables)

MODES = ["status", "research", "audit", "screens", "store", "aso"]
STUBS = ["aso"]
TRIGGERS = ("мобильное приложение", "приложение на Android/iOS", "React Native", "Expo", "onboarding", "splash",
            "стартовый экран", "tab bar", "нижняя навигация", "paywall", "push-уведомления", "разрешения",
            "удаление аккаунта", "отправка в Google Play / App Store", "store review", "жалобы в отзывах",
            "экраны приложения", "/landing")
CONTRACT_SECTIONS = ["Layout", "Audit file", "Owners", "Boundary", "Freshness", "Language"]
TOPICS = ["canon", "onboarding", "complaints", "stack-store", "domain:<name>"]


def mode_table(text):
    return [(m, f) for m, f in re.findall(r"^\| `([a-z]+)` \| [^|]+ \| `([^`]+)` \|$", sections(text)["Modes"], re.M)]


def mode_text(mode):
    return read(MODES_DIR / f"{mode}.md")


def shape(text):
    """Line kinds of a stub: heading, blank, text, label, stub line."""
    kinds = []
    for line in text.rstrip("\n").splitlines():
        if line.startswith("# Mode: "):
            kinds.append("heading")
        elif not line.strip():
            kinds.append("blank")
        elif line.startswith("- **"):
            kinds.append(line.split(":**")[0] + ":**")
        elif line == NOT_IMPLEMENTED:
            kinds.append("stub")
        else:
            kinds.append("text")
    return kinds


class EntryPointTest(unittest.TestCase):
    def setUp(self):
        self.text = read(SKILL_MD)
        self.front = frontmatter(self.text)
        self.description = re.search(r"^description: (.*)$", self.front, re.M).group(1)

    def test_name_and_description_triggers(self):
        self.assertIn("name: mobile-app", self.front)
        for t in TRIGGERS:
            with self.subTest(trigger=t):
                self.assertIn(t, self.description)
        for form in ("`/mobile-app research <topic>`", "`/mobile-app audit <screen|flow>`", "`/mobile-app screens <flow>`",
                     "`/mobile-app store <android|ios>`"):
            self.assertIn(form, self.description)

    def test_only_the_two_scripts_and_read_are_allowed(self):
        allowed = re.search(r"^allowed-tools: (.*)$", self.front, re.M).group(1)
        scripts = ("mobile_app_status.py", "freshness.py")
        self.assertEqual(allowed, ", ".join([f"Bash(python3 ~/.claude/skills/mobile-app/scripts/{s}:*)" for s in scripts]
                                            + ["Read"]))
        for s in scripts:
            self.assertTrue((SKILL / "scripts" / s).is_file(), s)

    def test_modes_table_lists_every_mode_file_and_nothing_else(self):
        table = mode_table(self.text)
        self.assertEqual([m for m, _ in table], MODES)
        self.assertEqual([f for _, f in table], [f"references/modes/{m}.md" for m in MODES])
        self.assertEqual(sorted(p.stem for p in MODES_DIR.glob("*.md")), sorted(MODES))

    def test_status_runs_the_script_and_never_improvises(self):
        routing = sections(self.text)["Routing"]
        self.assertIn("python3 ~/.claude/skills/mobile-app/scripts/mobile_app_status.py", routing)
        self.assertIn("never assemble the status another way", routing)

    def test_the_landing_zone_is_checked_before_the_mode_lookup(self):
        routing = sections(self.text)["Routing"]
        self.assertLess(routing.index("**A request from the `/landing` zone**"), routing.index("**A mode from the table**"))
        for needle in ("checked before the mode lookup", "/landing audit <page>", "обе зоны",
                       "references/contract.md#boundary"):
            self.assertIn(needle, routing)

    def test_stale_facts_are_checked_before_a_stack_or_store_answer(self):
        routing = sections(self.text)["Routing"]
        self.assertIn("python3 ~/.claude/skills/mobile-app/scripts/freshness.py", routing)

    def test_every_relative_link_reaches_a_file_and_its_heading(self):
        for path, anchor in re.findall(r"\]\(((?:references/)[^)#]+)(?:#([a-z0-9-]+))?\)", self.text):
            with self.subTest(link=path):
                target = SKILL / path
                self.assertTrue(target.exists())
                if anchor:
                    self.assertIn(anchor, heading_anchors(read(target)))


class ModeFileTest(unittest.TestCase):
    def test_every_mode_file_has_the_mode_shape(self):
        for mode in MODES:
            text = mode_text(mode)
            with self.subTest(mode=mode):
                self.assertTrue(text.startswith(f"# Mode: {mode}\n"))
                for label in ("- **Inputs:**", "- **Outputs:**", "- **Contract:**"):
                    self.assertIn(label, text)
                self.assertRegex(text, r"- \*\*Contract:\*\*.*\(\.\./contract\.md#[a-z-]+\)")

    def test_procedures_are_procedures_and_stubs_are_stubs(self):
        for mode in MODES:
            text = mode_text(mode)
            with self.subTest(mode=mode):
                if mode in STUBS:
                    self.assertTrue(text.rstrip().endswith(NOT_IMPLEMENTED))
                    self.assertNotIn("Procedure", sections(text))
                else:
                    self.assertNotIn(NOT_IMPLEMENTED, text)
                    self.assertIn("Procedure", sections(text))

    def test_the_aso_stub_has_the_shape_of_the_landing_stub(self):
        landing_stub = read(LANDING / "references" / "modes" / "draft.md")
        self.assertEqual(shape(mode_text("aso")), shape(landing_stub))
        self.assertEqual(mode_text("aso").rstrip("\n").splitlines()[-1], NOT_IMPLEMENTED)

    def test_every_relative_link_in_a_mode_file_reaches_a_file_and_its_heading(self):
        for mode in MODES:
            for path, anchor in re.findall(r"\]\((\.\.[^)#]*)(?:#([a-z0-9-]+))?\)", mode_text(mode)):
                with self.subTest(mode=mode, link=f"{path}#{anchor}"):
                    target = (MODES_DIR / path).resolve()
                    self.assertTrue(target.exists())
                    if anchor:
                        self.assertIn(anchor, heading_anchors(read(target)))

    def test_mode_outputs_are_paths_of_the_layout(self):
        layout = sections(read(CONTRACT))["Layout"]
        for mode in MODES:
            line = next(l for l in mode_text(mode).splitlines() if l.startswith("- **Outputs:**"))
            for path in re.findall(r"`(docs/[^`]+)`", line):
                with self.subTest(mode=mode, path=path):
                    self.assertIn(path, layout)


class ResearchBriefTest(unittest.TestCase):
    def setUp(self):
        self.text = mode_text("research")

    def test_every_topic_has_a_row_and_a_notes_name(self):
        (header, rows), = tables(sections(self.text)["Topics"])
        self.assertEqual([r[0] for r in rows], TOPICS)
        self.assertIn("docs/_local/research_notes/YYYY-MM-DD-mobile-app/<topic>.md", self.text)

    def test_the_brief_rechecks_stale_facts_and_closes_gaps_instead_of_repeating(self):
        procedure = sections(self.text)["Procedure"]
        for needle in ("freshness.py", "Gaps", "не пересказывает"):
            self.assertIn(needle, procedure)
        brief = sections(self.text)["Brief"]
        for needle in ("UNVERIFIED", "дословной цитатой", "## Sources read", "дата чтения", "по-английски", "Not verified"):
            with self.subTest(needle=needle):
                self.assertIn(needle, brief)

    def test_the_browser_rule_points_at_the_global_rule_and_no_isolated_context(self):
        self.assertNotIn("isolatedContext", self.text)
        procedure = sections(self.text)["Procedure"]
        for needle in ("`~/.claude/CLAUDE.md` §Playwright MCP", "WebFetch", "`browser_tabs` `action: \"new\"`",
                       "не больше одного агента"):
            with self.subTest(needle=needle):
                self.assertIn(needle, procedure)


class ContractTest(unittest.TestCase):
    def setUp(self):
        self.text = read(CONTRACT)
        self.sections = sections(self.text)
        self.status = script("mobile_app_status")

    def test_sections_in_order(self):
        self.assertEqual(list(self.sections), CONTRACT_SECTIONS)

    def test_layout_names_every_store(self):
        layout = self.sections["Layout"]
        for path in ("docs/mobile-app/audits/<target>.md", "docs/_local/research_notes/YYYY-MM-DD-mobile-app/<topic>.md",
                     "docs/_local/reports/YYYY-MM-DD-mobile-app-<flow>.html",
                     "docs/_local/mobile-app/shots/YYYY-MM-DD-<target>-<platform>-<screen>.png"):
            self.assertIn(path, layout)

    def test_owners_table_is_the_status_list(self):
        (_, rows), = tables(self.sections["Owners"])
        self.assertEqual([r[0] for r in rows], list(self.status.OWNERS))

    def test_the_audit_example_is_valid_against_the_checklist(self):
        audit = self.sections["Audit file"]
        example = re.search(r"```markdown\n(.*?)\n```", audit, re.S).group(1)
        checked = re.search(r"^\*\*Checked:\*\* (.*)$", example, re.M).group(1).split(", ")
        ids = {r[0] for h, rows in tables(read(CHECKLIST)) if h[:1] == ["id"] for r in rows}
        self.assertEqual([c for c in checked if c not in ids], [])
        (header, rows), = tables(example.split("## Findings", 1)[1])
        self.assertEqual(header, list(self.status.REQUIRED_COLUMNS))
        for row in rows:
            finding = dict(zip(header, row))
            with self.subTest(item=finding["item"]):
                self.assertIn(finding["item"], checked)
                self.assertIn(finding["owner"], self.status.OWNERS)
                self.assertTrue(finding["evidence"].startswith(self.status.EVIDENCE_FORMS))
        self.assertLess(example.index("Находка — область внимания"), example.index("## Scope"))
        self.assertNotIn("Находка — область внимания", audit.replace(example, ""))

    def test_freshness_names_the_offsets_and_the_epistemic_rule(self):
        body = self.sections["Freshness"]
        for needle in ("`checked` + 3 месяца", "`checked` + 6 месяцев", "`checked` + 12 месяцев", "2027-02-28",
                       "~/.claude/rules/epistemic.md", "FROM TRAINING", "scripts/freshness.py"):
            with self.subTest(needle=needle):
                self.assertIn(needle, body)


if __name__ == "__main__":
    unittest.main()
