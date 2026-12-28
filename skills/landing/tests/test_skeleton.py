"""Tests for the /landing entry point, its mode stubs and the contract they cite.

Run: python3 -m unittest discover -s ~/.claude/skills/landing/tests -v
"""
import ast
import re
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
SEO = SKILL.parent / "seo"
SKILL_MD = SKILL / "SKILL.md"
CONTRACT = SKILL / "references" / "contract.md"
SEO_CONTRACT = SEO / "references" / "contract.md"
MODES_DIR = SKILL / "references" / "modes"

MODES = ("status", "audit", "draft")
MODE_FILES = MODES[1:]
STUB_MODES = ("draft",)
CHECKLIST = SKILL / "references" / "checklist.md"
TRIGGERS = ("конверсия", "посадочная страница", "первый экран", "призыв к действию", "Почему мы", "мобильная вёрстка",
            "запись на приём", "кнопка звонка", "/seo")
NOT_IMPLEMENTED = "Режим не реализован."

# The 19 blocks of /landing in audit-pass order, then the 7 of /seo; the contract's §Blocks table is checked against this copy.
LANDING_BLOCKS = ("measurement", "functional-bugs", "speed", "mobile-layout", "message-match", "first-screen",
                  "value-proposition", "primary-cta", "booking-path", "contact-channels", "forms", "social-proof",
                  "trust-signals", "why-us", "pricing", "objections-faq", "section-order", "distractions",
                  "copy-readability")
SEO_BLOCKS = ("seo-title", "seo-meta-description", "seo-url", "seo-h1", "seo-heading-outline", "seo-internal-links",
              "seo-structured-data")
TEXT_BLOCKS = ("message-match", "first-screen", "value-proposition", "primary-cta", "trust-signals", "why-us", "pricing",
               "objections-faq", "copy-readability")
SECTIONS = ("Layout", "Blocks", "Audit file", "Boundary", "Handoffs", "Sources", "Precedence and numbers", "Language")


def frontmatter(text):
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    return m.group(1) if m else ""


def sections(text):
    """`## ` sections by heading; a heading inside a code fence (the audit example) opens nothing."""
    found, name, in_code = {}, None, False
    for line in text.splitlines():
        if line.startswith("```"):
            in_code = not in_code
        if not in_code and line.startswith("## "):
            name = line[3:].strip()
            found[name] = []
        elif name is not None:
            found[name].append(line)
    return {k: "\n".join(v) for k, v in found.items()}


def section(text, heading):
    return sections(text)[heading]


def mode_table(text):
    """Modes named in the first column of the `## Modes` table."""
    return re.findall(r"^\| `([a-z]+)` \|", section(text, "Modes"), re.M)


def table_cells(body):
    """Data rows of the first table in `body` as lists of cells, backticks around a whole cell dropped."""
    rows = []
    for line in body.splitlines():
        if line.startswith("|") and not re.fullmatch(r"\|[-| :]+\|", line):
            rows.append([c.strip().strip("`") for c in line.strip().strip("|").split("|")])
    return rows[1:]


def stub(mode):
    return (MODES_DIR / f"{mode}.md").read_text(encoding="utf-8")


def stray_paths(stub_text, contract_text):
    """`docs/…` paths a stub names as input or output that the contract's Layout does not hold."""
    layout = section(contract_text, "Layout")
    io_lines = [l for l in stub_text.splitlines() if l.startswith(("- **Inputs:**", "- **Outputs:**"))]
    paths = [p for l in io_lines for p in re.findall(r"`(docs/[^`]+)`", l)]
    return [p for p in paths if p not in layout]


def restated_rules(stub_text, contract_text, min_len=40):
    """Contract prose lines a stub copies; headings and the path blocks are shared vocabulary, not rules."""
    rules, in_code = [], False
    for line in contract_text.splitlines():
        if line.startswith("```"):
            in_code = not in_code
            continue
        s = line.strip().lstrip("-").strip()
        if not in_code and not line.startswith("#") and len(s) > min_len:
            rules.append(s)
    return [r for r in rules if r in stub_text]


def imported_modules(source):
    """Top-level module names a source imports; string literals and comments naming a module do not count."""
    names = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names


class EntryPointTest(unittest.TestCase):
    def setUp(self):
        self.text = SKILL_MD.read_text(encoding="utf-8")
        self.description = re.search(r"^description: (.*)$", frontmatter(self.text), re.M).group(1)

    def test_exactly_three_modes_in_table_order(self):
        self.assertEqual(mode_table(self.text), list(MODES))

    def test_every_mode_but_status_has_a_file(self):
        self.assertEqual(sorted(p.stem for p in MODES_DIR.glob("*.md")), sorted(MODE_FILES))

    def test_description_carries_the_triggers_and_the_neighbour(self):
        self.assertIn("name: landing", frontmatter(self.text))
        for t in TRIGGERS:
            self.assertIn(t, self.description)

    def test_description_names_the_modes_and_leaves_their_state_to_the_body(self):
        # The description loads into every session, so which mode is a stub lives in the body's routing.
        self.assertNotIn("Working so far", self.description)
        for form in ("`/landing audit <page>`", "`/landing draft <page> <block>`"):
            self.assertIn(form, self.description)

    def test_only_the_three_scripts_the_adr_matcher_and_read_are_allowed(self):
        allowed = re.search(r"^allowed-tools: (.*)$", frontmatter(self.text), re.M).group(1)
        scripts = ("landing_status.py", "psi_fetch.py", "device_split.py")
        # Step 4 runs the read-only ADR matcher of docs-for-agents through the /seo Precedence.
        matcher = SKILL.parent / "docs-for-agents" / "scripts" / "adr_affects.py"
        self.assertEqual(allowed, ", ".join([f"Bash(python3 ~/.claude/skills/landing/scripts/{s}:*)" for s in scripts]
                                            + ["Bash(python3 ~/.claude/skills/docs-for-agents/scripts/adr_affects.py:*)", "Read"]))
        for s in scripts:
            self.assertTrue((SKILL / "scripts" / s).is_file(), s)
        self.assertTrue(matcher.is_file())

    def test_status_runs_the_script_and_never_improvises(self):
        routing = section(self.text, "Routing")
        self.assertIn("python3 ~/.claude/skills/landing/scripts/landing_status.py", routing)
        self.assertIn("never assemble the status another way", routing)

    def test_routing_names_the_neighbour_and_handles_both_zones(self):
        routing = section(self.text, "Routing")
        self.assertIn("/seo", routing)
        self.assertIn("<page>", routing)
        self.assertIn("обе зоны", routing)
        self.assertIn("references/contract.md#boundary", routing)

    def test_the_neighbour_zone_is_checked_before_the_mode_lookup(self):
        # `/landing audit <page title>` fits a stub mode and the /seo zone at once; the order decides which reply the author gets.
        routing = section(self.text, "Routing")
        self.assertLess(routing.index("**A request from the `/seo` zone**"), routing.index("**A mode from the table**"))
        self.assertIn("checked before the mode lookup", routing)


def heading_anchors(text):
    """Anchors of every `## ` and `### ` heading outside code fences."""
    anchors, in_code = set(), False
    for line in text.splitlines():
        if line.startswith("```"):
            in_code = not in_code
        elif not in_code and line.startswith(("## ", "### ")):
            anchors.add(line.lstrip("#").strip().lower().replace(" ", "-"))
    return anchors


def has_mode_shape(test, mode, text):
    test.assertTrue(text.startswith(f"# Mode: {mode}\n"))
    for label in ("- **Inputs:**", "- **Outputs:**", "- **Contract:**"):
        test.assertIn(label, text)
    test.assertRegex(text, r"- \*\*Contract:\*\*.*\(\.\./contract\.md#[a-z-]+\)")


class StubTest(unittest.TestCase):
    def test_each_stub_has_its_shape(self):
        for mode in STUB_MODES:
            with self.subTest(mode=mode):
                text = stub(mode)
                has_mode_shape(self, mode, text)
                self.assertIn(NOT_IMPLEMENTED, text)
                self.assertTrue(text.rstrip().endswith(NOT_IMPLEMENTED))

    def test_contract_anchors_cited_by_stubs_exist(self):
        anchors = {h.lower().replace(" ", "-") for h in sections(CONTRACT.read_text(encoding="utf-8"))}
        for mode in MODE_FILES:
            for anchor in re.findall(r"\(\.\./contract\.md#([a-z-]+)\)", stub(mode)):
                with self.subTest(mode=mode, anchor=anchor):
                    self.assertIn(anchor, anchors)


class ProcedureTest(unittest.TestCase):
    """`audit` is a procedure: the router follows its `## Procedure` instead of printing it."""

    def setUp(self):
        self.text = stub("audit")

    def test_the_audit_file_keeps_the_mode_shape_and_is_no_stub(self):
        has_mode_shape(self, "audit", self.text)
        self.assertNotIn(NOT_IMPLEMENTED, self.text)
        self.assertIn("Procedure", sections(self.text))

    def test_the_procedure_names_its_scripts(self):
        procedure = section(self.text, "Procedure")
        for script in ("psi_fetch.py", "device_split.py", "landing_status.py"):
            with self.subTest(script=script):
                self.assertIn(script, procedure)

    def test_the_ga4_step_reads_both_access_paths_and_leaves_the_shift_to_the_script(self):
        step = re.search(r"^9\. .*?(?=^10\. )", section(self.text, "Procedure"), re.S | re.M).group(0)
        self.assertNotIn("не собирает", step)
        for needle in ("analytics-mcp", "run_report", "landingPagePlusQueryString", "deviceCategory", "eventName", "Playwright",
                       "ga4/YYYY-MM-DD-<page>.csv", "device_split.py", "Пропущено без GA4", "эвристика"):
            with self.subTest(needle=needle):
                self.assertIn(needle, step)

    def test_the_psi_step_names_the_basis_and_the_evidence_form_and_cites_the_contract(self):
        procedure = section(self.text, "Procedure")
        step = re.search(r"^8\. .*?(?=^9\. )", procedure, re.S | re.M).group(0)
        for needle in ("измерено psi", "PSI <strategy> <метрика>", "эвристика", "(../contract.md#audit-file)",
                       "(../contract.md#sources)"):
            with self.subTest(needle=needle):
                self.assertIn(needle, step)

    def test_the_checklist_pass_takes_the_basis_from_the_psi_and_ga4_steps(self):
        procedure = section(self.text, "Procedure")
        step = re.search(r"^10\. .*?(?=^11\. )", procedure, re.S | re.M).group(0)
        for needle in ("`basis`", "шагам 8 и 9", "эвристика"):
            with self.subTest(needle=needle):
                self.assertIn(needle, step)

    def test_every_relative_link_reaches_a_file_and_its_heading(self):
        links = re.findall(r"\]\((\.\.[^)#]*\.md)(?:#([a-z0-9-]+))?\)", self.text)
        self.assertTrue(links)
        for path, anchor in links:
            with self.subTest(link=f"{path}#{anchor}"):
                target = (MODES_DIR / path).resolve()
                self.assertTrue(target.is_file())
                if anchor:
                    self.assertIn(anchor, heading_anchors(target.read_text(encoding="utf-8")))

    def test_the_procedure_cites_the_checklist_instead_of_restating_it(self):
        self.assertIn("../checklist.md", self.text)
        self.assertEqual(restated_rules(self.text, CHECKLIST.read_text(encoding="utf-8")), [])


class ContractShapeTest(unittest.TestCase):
    def setUp(self):
        self.contract = CONTRACT.read_text(encoding="utf-8")

    def test_the_documented_sections_in_order(self):
        self.assertEqual(list(sections(self.contract)), list(SECTIONS))

    def test_stub_paths_are_in_the_layout(self):
        for mode in MODE_FILES:
            with self.subTest(mode=mode):
                self.assertEqual(stray_paths(stub(mode), self.contract), [])

    def test_stubs_cite_rules_instead_of_restating_them(self):
        for mode in MODE_FILES:
            with self.subTest(mode=mode):
                self.assertEqual(restated_rules(stub(mode), self.contract), [])

    def test_both_checks_catch_a_broken_stub(self):
        text = stub("draft")
        broken = text.replace("`docs/landing/drafts/<page>-<block>.md`", "`docs/landing/foo.md`")
        self.assertEqual(set(stray_paths(broken, self.contract)), {"docs/landing/foo.md"})
        rule = next(l for l in section(self.contract, "Handoffs").splitlines() if l.startswith("- ") and len(l) > 40)
        self.assertTrue(restated_rules(text + "\n" + rule[2:] + "\n", self.contract))

    def test_layout_names_both_stores_and_the_age_threshold_without_a_number(self):
        layout = section(self.contract, "Layout")
        for path in ("docs/landing/audits/<page>.md", "docs/landing/drafts/<page>-<block>.md",
                     "docs/_local/landing/shots/YYYY-MM-DD-<page>-<lang>-<viewport>-fold.png",
                     "docs/_local/landing/shots/YYYY-MM-DD-<page>-<lang>-<viewport>.png",
                     "docs/_local/landing/ga4/YYYY-MM-DD-<page>.csv",
                     "docs/_local/landing/psi/YYYY-MM-DD-<page>-<lang>-<strategy>.json"):
            self.assertIn(path, layout)
        line = next(l for l in layout.splitlines() if "AUDIT_MAX_AGE_DAYS" in l)
        self.assertNotRegex(line, r"\d")

    def test_layout_defines_the_snapshot_window_the_language_and_the_strategy(self):
        layout = section(self.contract, "Layout")
        for needle in ("390×844", "1440×900", "`<lang>` — `[a-z]{2}`", "`<strategy>` — `mobile` или `desktop`"):
            self.assertIn(needle, layout)

    def test_blocks_are_26_slugs_in_audit_pass_order(self):
        rows = table_cells(section(self.contract, "Blocks"))
        self.assertEqual([r[0] for r in rows], list(LANDING_BLOCKS + SEO_BLOCKS))
        self.assertEqual({r[0]: r[1] for r in rows},
                         {**{b: "/landing" for b in LANDING_BLOCKS}, **{b: "/seo" for b in SEO_BLOCKS}})
        self.assertTrue(all(r[3] for r in rows), "every block carries a scope line")

    def test_nine_blocks_are_marked_text(self):
        rows = table_cells(section(self.contract, "Blocks"))
        self.assertEqual([r[0] for r in rows if r[2] == "текстовый"], list(TEXT_BLOCKS))

    def test_boundary_maps_every_seo_block_to_its_command(self):
        rows = {r[0]: r for r in table_cells(section(self.contract, "Boundary")) if r[0].startswith("seo-")}
        self.assertEqual(sorted(rows), sorted(SEO_BLOCKS))
        for block, row in rows.items():
            with self.subTest(block=block):
                self.assertEqual(row[1], "/seo")
                self.assertEqual(row[2], "/seo audit internal-links" if block == "seo-internal-links" else "/seo page <page>")

    def test_boundary_leaves_the_rest_to_landing_and_keeps_the_h1_cut_and_the_cluster_rule(self):
        boundary = section(self.contract, "Boundary")
        rest = [r for r in table_cells(boundary) if not r[0].startswith("seo-")]
        self.assertEqual([r[1:] for r in rest], [["/landing", "/landing"]])
        for needle in ("`value-proposition`", "`seo-h1`", "docs/seo/core.csv", "обе позиции", "сверять не с чем", "docs/seo/map.md"):
            self.assertIn(needle, boundary)

    def test_sources_are_exactly_four(self):
        sources = re.findall(r"^\| `([a-z0-9-]+)` \|", section(self.contract, "Sources"), re.M)
        self.assertEqual(sources, ["page-browser", "ga4", "psi", "manual"])

    def test_a_foreign_page_is_opened_only_from_a_link_and_only_to_read(self):
        sources = section(self.contract, "Sources")
        rule = next(l for l in sources.splitlines() if l.startswith("Чужие страницы."))
        for needle in ("стоит на разбираемой странице", "social-proof.8", "Дальше по ссылкам оттуда он не идёт", "не входит в аккаунт",
                       "не отправляет форму или сообщение", "не начинает запись или звонок", "не проверена, а не находка"):
            with self.subTest(needle=needle):
                self.assertIn(needle, rule)
        self.assertIn("чужих страниц из [Sources](../contract.md#sources)", stub("audit"))

    def test_psi_and_ga4_rows_carry_the_key_rules_and_the_two_access_paths(self):
        rows = {r[0]: r[1] for r in table_cells(section(self.contract, "Sources"))}
        for needle in ("`$CLAUDE_PSI_KEY_FILE`", "`~/.claude/.psi-key`", "заголовк", "не попадает в сохранённый ответ",
                       "chmod 600", "`X-goog-api-key`", "429"):
            with self.subTest(source="psi", needle=needle):
                self.assertIn(needle, rows["psi"])
        for needle in ("`analytics-mcp`", "Playwright", "агрегат", "не сохраняются"):
            with self.subTest(source="ga4", needle=needle):
                self.assertIn(needle, rows["ga4"])

    def test_audit_file_pins_the_header_lines_columns_and_levels(self):
        audit = section(self.contract, "Audit file")
        for needle in ("**Date:**", "**Commit:**", "**Files:**", "40 hex", ".gitignore", "`block`, `problem`, `basis`, `severity`, "
                       "`action_type`, `owner`, `action`", "| file |", "| commit |", "| row |", "эвристика", "high", "investigate"):
            self.assertIn(needle, audit)

    def test_audit_file_pins_the_mode_columns_sections_and_evidence_rules(self):
        audit = section(self.contract, "Audit file")
        for needle in ("`item`", "`evidence`", "`lang`", "`all`", "## Scope", "## Owner answers", "## Questions for the owner",
                       "shot <lang>-<viewport> y=", "\\|", "80 знаков"):
            with self.subTest(needle=needle):
                self.assertIn(needle, audit)

    def test_the_audit_example_is_a_whole_audit_and_the_attention_line_lives_only_there(self):
        audit = section(self.contract, "Audit file")
        example = re.search(r"```markdown\n(.*?)\n```", audit, re.S).group(1)
        order = [example.index(h) for h in ("## Scope", "## Owner answers", "## Findings", "## Questions for the owner")]
        self.assertEqual(order, sorted(order))
        self.assertIn("Находка — область внимания", example)
        self.assertLess(example.index("Находка — область внимания"), example.index("## Scope"))
        lines = example.splitlines()
        start = next(i for i, l in enumerate(lines) if l.startswith("| block |"))
        table = []
        for l in lines[start:]:
            if not l.startswith("|"):
                break
            table.append(l)
        self.assertGreater(len(table), 2, "the example carries findings")
        self.assertEqual({l.count("|") for l in table}, {table[0].count("|")}, "every example row has the header's cell count")
        self.assertNotIn("Находка — область внимания", audit.replace(example, ""))

    def test_handoffs_name_the_five_keys(self):
        handoffs = section(self.contract, "Handoffs")
        for key in ("page", "block", "problem", "severity", "command"):
            self.assertIn(f"`{key}`", handoffs)
        self.assertIn("JSON Lines", handoffs)

    def test_precedence_and_number_provenance_are_links_not_copies(self):
        body = section(self.contract, "Precedence and numbers")
        self.assertIn("../../seo/references/contract.md#precedence", body)
        self.assertIn("../../seo/references/contract.md#number-provenance", body)
        seo = sections(SEO_CONTRACT.read_text(encoding="utf-8"))
        linked = "\n".join(seo["Precedence"].splitlines() + seo["Number provenance"].splitlines())
        self.assertEqual(restated_rules(self.contract, linked), [])


class NoNeighbourImportTest(unittest.TestCase):
    """The skills meet through the status scripts' CLI and the `owner` field, never through code (ADR-017)."""

    def test_no_landing_script_imports_a_seo_module(self):
        seo_modules = {p.stem for p in (SEO / "scripts").glob("*.py")}
        for script in sorted((SKILL / "scripts").glob("*.py")):
            with self.subTest(script=script.name):
                self.assertEqual(imported_modules(script.read_text(encoding="utf-8")) & seo_modules, set())

    def test_the_check_reads_imports_and_not_substrings(self):
        self.assertEqual(imported_modules("import md_tables\nfrom seo_status import x\nimport os.path"), {"md_tables", "seo_status", "os"})
        self.assertEqual(imported_modules("NAME = 'md_tables'  # import seo_status\nfrom . import seo_status"), set())


if __name__ == "__main__":
    unittest.main()
