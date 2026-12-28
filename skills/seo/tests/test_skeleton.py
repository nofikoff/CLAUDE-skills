"""Tests for the /seo entry point, its mode stubs and the contract they cite.

Run: python3 -m unittest discover -s ~/.claude/skills/seo/tests -v
"""
import ast
import re
import sys
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "scripts"))

import catalog  # noqa: E402

LANDING = SKILL.parent / "landing"
SKILL_MD = SKILL / "SKILL.md"
CONTRACT = SKILL / "references" / "contract.md"
MODES_DIR = SKILL / "references" / "modes"

MODES = ("status", "domain", "core", "map", "expert", "article", "page", "positions", "competitors", "links", "audit")
MODE_FILES = MODES[1:]
IMPLEMENTED = ("domain", "core", "map", "article", "audit")
STUBS = tuple(m for m in MODE_FILES if m not in IMPLEMENTED)
TRIGGERS = ("SEO", "семантическое ядро", "база знаний", "перелинковка", "позиции", "конкурент", "требования к статье",
            "страница эксперта", "внешние ссылки", "аудит перелинковки", "битые ссылки")
NOT_IMPLEMENTED = "Режим не реализован."


def frontmatter(text):
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    return m.group(1) if m else ""


def mode_table(text):
    """Modes named in the first column of the `## Modes` table."""
    section = text.split("## Modes", 1)[1].split("\n## ", 1)[0]
    return re.findall(r"^\| `([a-z]+)` \|", section, re.M)


def stub(mode):
    return (MODES_DIR / f"{mode}.md").read_text(encoding="utf-8")


class EntryPointTest(unittest.TestCase):
    def setUp(self):
        self.text = SKILL_MD.read_text(encoding="utf-8")

    def test_exactly_eleven_modes_in_table_order(self):
        self.assertEqual(mode_table(self.text), list(MODES))

    def test_every_mode_but_status_has_a_file(self):
        self.assertEqual(sorted(p.stem for p in MODES_DIR.glob("*.md")), sorted(MODE_FILES))

    def test_description_carries_the_triggers(self):
        fm = frontmatter(self.text)
        self.assertIn("name: seo", fm)
        description = re.search(r"^description: (.*)$", fm, re.M).group(1)
        for t in TRIGGERS:
            self.assertIn(t, description)

    def test_description_and_routing_name_the_neighbour_and_handle_both_zones(self):
        description = re.search(r"^description: (.*)$", frontmatter(self.text), re.M).group(1)
        self.assertIn("/landing", description)
        routing = section(self.text, "Routing")
        for needle in ("/landing", "<page>", "обе зоны", "../landing/references/contract.md#boundary"):
            self.assertIn(needle, routing)

    def test_the_neighbour_zone_is_checked_before_the_mode_lookup(self):
        # `/seo article <first-screen request>` fits a mode and the /landing zone at once; the order decides which reply the author gets.
        routing = section(self.text, "Routing")
        self.assertLess(routing.index("**A request from the `/landing` zone**"), routing.index("**A mode from the table**"))
        self.assertIn("checked before the mode lookup", routing)

    def test_status_runs_the_script_and_never_improvises(self):
        self.assertIn("python3 ~/.claude/skills/seo/scripts/seo_status.py", self.text)
        self.assertIn("never assemble the status another way", self.text)

    def test_stub_routing_lives_in_the_body_not_the_description(self):
        # The description loads into every session, so which modes are stubs lives in the body's routing.
        description = re.search(r"^description: (.*)$", frontmatter(self.text), re.M).group(1)
        self.assertNotIn("Working so far", description)
        for mode in ("domain", "core", "map", "expert", "article", "page", "positions", "competitors", "links", "audit"):
            self.assertIn(mode, description)
        self.assertIn("without `Режим не реализован.` is a procedure", self.text)

    def test_map_scripts_are_allowed_and_rules_point_at_the_map(self):
        fm = frontmatter(self.text)
        for script in ("site_crawl.py", "seo_map.py"):
            self.assertIn(f"Bash(python3 ~/.claude/skills/seo/scripts/{script}:*)", fm)
        self.assertIn("docs/seo/map.md", section(self.text, "Hard rules"))

    def test_core_scripts_are_allowed_but_not_the_code_runner(self):
        fm = frontmatter(self.text)
        for script in ("seo_core.py", "gsc_fetch.py"):
            self.assertIn(f"Bash(python3 ~/.claude/skills/seo/scripts/{script}:*)", fm)
        # browser_run_code_unsafe executes arbitrary code: each load stays an approval (ADR-043).
        self.assertNotIn("browser_run_code_unsafe", fm)

    def test_article_script_is_allowed_and_the_history_of_an_article_is_conditional(self):
        self.assertIn("Bash(python3 ~/.claude/skills/seo/scripts/seo_article.py:*)", frontmatter(self.text))
        rule = next(l for l in section(self.text, "Hard rules").splitlines() if l.startswith("8."))
        self.assertIn("only when", rule)
        self.assertIn("history", rule)

    def test_audit_script_is_allowed_and_project_edits_stay_approvals(self):
        fm = frontmatter(self.text)
        self.assertIn("Bash(python3 ~/.claude/skills/seo/scripts/seo_audit.py:*)", fm)
        # Step 9 edits another project's code: git and Edit stay under a permission prompt by design.
        for tool in ("Bash(git", "Edit", "Write"):
            self.assertNotIn(tool, fm)
        # Precedence runs this read-only matcher in audit and article; a prompt on it guards nothing.
        self.assertIn("Bash(python3 ~/.claude/skills/docs-for-agents/scripts/adr_affects.py:*)", fm)

    def test_rule_six_keeps_its_bans_and_allows_external_advice(self):
        rule = next(l for l in section(self.text, "Hard rules").splitlines() if l.startswith("6."))
        for needle in ("Wikipedia", 'rel="sponsored"', "No buying weight-passing links", "no link exchanges",
                       "Internal links are the subject of `audit`"):
            self.assertIn(needle, rule)
        # The blanket ban was narrowed on the author's word (2026-10-23): proposals carry external-link advice.
        self.assertNotIn("no advice about external links", rule)

    def test_rule_two_accepts_a_registry_source(self):
        rule = next(l for l in section(self.text, "Hard rules").splitlines() if l.startswith("2."))
        self.assertIn("references/sources.md", rule)
        self.assertIn("checked in this session", rule)
        # A stored claim of the same article is not checked twice; a new or changed one is (author, 2026-12-28).
        self.assertIn("stored in its brief with a `checked` date counts as checked", rule)
        self.assertIn("added or changed now is checked now", rule)

    def test_the_mode_table_and_the_audit_mode_name_every_group_of_the_catalog(self):
        row = next(l for l in self.text.splitlines() if l.startswith("| `audit` |"))
        intro = stub("audit").split("- **Inputs:**", 1)[0]
        for group in catalog.GROUPS:
            with self.subTest(group=group):
                self.assertIn(f"`{group}`", row)
                self.assertIn(f"`{group}`", intro)

    def test_bans_shared_by_the_modes_are_hard_rules(self):
        # Stated once here instead of in every mode; the modes keep only their allowed channels in **Boundaries**.
        rules = section(self.text, "Hard rules").splitlines()
        boundaries = next(l for l in rules if l.startswith("11."))
        for needle in ("**Boundaries**", "WebFetch", "WebSearch", "`mcp__*`", "no edit of the site's code or content"):
            self.assertIn(needle, boundaries)
        self.assertIn("The author never sees a draft or a brief with findings", next(l for l in rules if l.startswith("12.")))
        for mode in ("domain", "core", "map", "article", "audit"):
            with self.subTest(mode=mode):
                self.assertIn("**Boundaries.** ", stub(mode))


class StubTest(unittest.TestCase):
    def test_each_mode_file_has_its_shape(self):
        for mode in MODE_FILES:
            with self.subTest(mode=mode):
                text = stub(mode)
                self.assertTrue(text.startswith(f"# Mode: {mode}\n"))
                for label in ("- **Inputs:**", "- **Outputs:**", "- **Contract:**"):
                    self.assertIn(label, text)
                self.assertRegex(text, r"- \*\*Contract:\*\*.*\(\.\./contract\.md#[a-z-]+\)")
                if mode in IMPLEMENTED:
                    self.assertNotIn(NOT_IMPLEMENTED, text)
                else:
                    self.assertIn(NOT_IMPLEMENTED, text)

    def test_domain_cites_the_domain_file_section(self):
        self.assertIn("(../contract.md#domain-file)", stub("domain"))

    def test_map_cites_the_map_file_section(self):
        self.assertIn("(../contract.md#map-file)", stub("map"))

    def test_page_reads_the_core_and_the_map_and_writes_no_file(self):
        text = stub("page")
        inputs, outputs = (next(l for l in text.splitlines() if l.startswith(f"- **{label}:**")) for label in ("Inputs", "Outputs"))
        self.assertIn("`docs/seo/core.csv`", inputs)
        self.assertIn("`docs/seo/map.md`", inputs)
        self.assertEqual(re.findall(r"`(docs/[^`]+)`", outputs), [])
        for anchor in ("core-csv", "map-file", "precedence"):
            self.assertIn(f"(../contract.md#{anchor})", text)

    def test_core_cites_its_sections_and_names_the_collector_round_trip(self):
        text = stub("core")
        for anchor in ("core-csv", "number-provenance", "source-contract", "sources"):
            self.assertIn(f"(../contract.md#{anchor})", text)
        for step in ("seo_core.py collect-code", "seo_core.py save -", "seo_core.py check -", "gsc_fetch.py"):
            self.assertIn(step, text)

    def test_audit_marks_hypotheses_in_chat(self):
        show = next(l for l in stub("audit").splitlines() if "**Show, in chat.**" in l)
        self.assertIn("«гипотеза»", show)

    def test_audit_fix_step_keeps_every_safety_condition(self):
        # Each needle is a safety condition of editing another project's code; a rewrite that drops one fails here.
        step = stub("audit").split("9. **Fix.**", 1)[1].split("\n10.", 1)[0]
        for needle in ("git status --porcelain", "no stash", "never as a batch", "ask «да» for this finding",
                       "the edit on the branch checked out", "created only on the author's «да»",
                       "one project branch per audit run", "process of the project's `CLAUDE.md` wins",
                       "the project's own checks", "revert this finding's edit, no commit", "leaves out the files this run wrote",
                       "through `/commit`",
                       "rejected: без причины", "no claim «из практики»", "push, merge request and the commit of the audit file"):
            self.assertIn(needle, step)

    def test_article_procedure_keeps_every_safety_condition(self):
        # Each needle guards the author's repository or a secret; a rewrite of the procedure that drops one fails here.
        text = stub("article")
        for needle in ("seo_article.py next", "seo_article.py check-brief", "seo_article.py check-draft", "seo_article.py scan",
                       "git worktree add --no-track", "Only on «да» run `git worktree add",
                       "before the first write into `docs/seo/`", "docs/_local/seo/",
                       "until it has no findings", "one block per message", "git diff --cached --name-only", "git mv",
                       "cancel the move", "git show -M --stat", "no push, no merge, no deploy", "seo_map.py reconcile",
                       "never switch a branch", "no HTML comments", "does not disclose", "goes through `/commit`",
                       "git -C <copy>"):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)
        self.assertLess(text.index("seo_article.py scan"), text.index("git mv"))
        # The scan reads the staged diff and the message, so it runs before /commit, never inside it.
        self.assertLess(text.index("git diff --cached --name-only"), text.index("Then `/commit` with exactly those files"))

    def test_article_boundaries_name_every_channel_its_steps_use(self):
        # Hard rule 11 reads Boundaries as the full list, so a channel only a step names is a banned one.
        boundaries = next(l for l in stub("article").splitlines() if l.startswith("**Boundaries.** "))
        for channel in ("browser_tabs", "browser_run_code_unsafe", "WebFetch", "`curl`", "WebSearch", "site_crawl.py",
                        "project's browser tool"):
            with self.subTest(channel=channel):
                self.assertIn(channel, boundaries)

    def test_article_checks_the_written_draft_with_the_flags_of_the_draft_check(self):
        # Without --against a relative image address is a finding, so a bare check fails a draft the author approved.
        step = stub("article").split("\n11. ", 1)[1].split("\n12. ", 1)[0]
        self.assertIn("`check-draft <page>` with the same flags as in step 10", step)

    def test_map_names_both_files_of_the_crawl(self):
        outputs = next(l for l in stub("map").splitlines() if l.startswith("- **Outputs:**"))
        for name in ("YYYY-MM-DD-links.csv", "YYYY-MM-DD-pages.csv"):
            self.assertIn(name, outputs)

    def test_article_asks_before_every_write_that_the_author_decides(self):
        # Three «да» in the order of the work: the brief, the draft, the transfer.
        steps = stub("article").split("## Procedure", 1)[1]
        self.assertEqual(len(re.findall(r"explicit «да»", steps)), 3)

    def test_content_stubs_read_the_map(self):
        for mode in ("expert", "article"):
            with self.subTest(mode=mode):
                inputs = next(l for l in stub(mode).splitlines() if l.startswith("- **Inputs:**"))
                self.assertIn("`docs/seo/map.md`", inputs)
        self.assertNotIn("competitors.md", next(l for l in stub("core").splitlines() if l.startswith("- **Inputs:**")))

    def test_contract_anchors_cited_by_stubs_exist(self):
        headings = re.findall(r"^## (.+)$", CONTRACT.read_text(encoding="utf-8"), re.M)
        anchors = {h.strip().lower().replace(" ", "-") for h in headings}
        for mode in MODE_FILES:
            for anchor in re.findall(r"\(\.\./contract\.md#([a-z-]+)\)", stub(mode)):
                with self.subTest(mode=mode, anchor=anchor):
                    self.assertIn(anchor, anchors)


def section(text, heading):
    return text.split(f"## {heading}\n", 1)[1].split("\n## ", 1)[0]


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


class ContractReferenceTest(unittest.TestCase):
    def setUp(self):
        self.contract = CONTRACT.read_text(encoding="utf-8")

    def test_stub_paths_are_in_the_layout(self):
        for mode in MODE_FILES:
            with self.subTest(mode=mode):
                self.assertEqual(stray_paths(stub(mode), self.contract), [])

    def test_stubs_cite_rules_instead_of_restating_them(self):
        for mode in MODE_FILES:
            with self.subTest(mode=mode):
                self.assertEqual(restated_rules(stub(mode), self.contract), [])

    def test_both_checks_catch_a_broken_stub(self):
        text = stub("core")
        self.assertEqual(set(stray_paths(text.replace("`docs/seo/core.csv`", "`docs/seo/foo.md`"), self.contract)), {"docs/seo/foo.md"})
        rule = next(l for l in section(self.contract, "Number provenance").splitlines() if len(l) > 40)
        self.assertTrue(restated_rules(text + "\n" + rule + "\n", self.contract))


class ChainReadingTest(unittest.TestCase):
    """The modes read the chain through `seo_status.py --next`, not through the position of a line in the full status."""

    def test_no_mode_file_relies_on_the_last_line(self):
        for mode in MODE_FILES:
            with self.subTest(mode=mode):
                self.assertNotIn("last line", stub(mode))

    def test_the_modes_that_check_the_chain_call_the_script_with_next(self):
        for mode in ("domain", "core", "map", "article", "audit"):
            with self.subTest(mode=mode):
                self.assertIn("seo_status.py --next", stub(mode))


def imported_modules(source):
    """Top-level module names a source imports; string literals and comments naming a module do not count."""
    names = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names


class NoNeighbourImportTest(unittest.TestCase):
    """The skills meet through the status scripts' CLI and the `owner` field, never through code (ADR-017)."""

    def test_the_contract_links_the_landing_boundary(self):
        self.assertIn("(../../landing/references/contract.md#boundary)", CONTRACT.read_text(encoding="utf-8"))

    def test_no_seo_script_imports_a_landing_module(self):
        landing_modules = {p.stem for p in (LANDING / "scripts").glob("*.py")}
        self.assertTrue(landing_modules, "the neighbour's scripts are not where the test looks")
        for script in sorted((SKILL / "scripts").glob("*.py")):
            with self.subTest(script=script.name):
                self.assertEqual(imported_modules(script.read_text(encoding="utf-8")) & landing_modules, set())

    def test_the_check_reads_imports_and_not_substrings(self):
        self.assertEqual(imported_modules("import md_tables\nfrom landing_status import x\nimport os.path"),
                         {"md_tables", "landing_status", "os"})
        self.assertEqual(imported_modules("NAME = 'landing_status'  # import landing_status\nfrom . import landing_status"), set())


if __name__ == "__main__":
    unittest.main()
