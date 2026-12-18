"""Regression for docs-doctor.py — run: python3 -m unittest discover -s ~/.claude/skills/docs-for-agents/tests -v"""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "docs-doctor.py"
CORPUS = HERE / "fixtures" / "doctor-corpus"
GOLDEN = HERE / "fixtures" / "doctor-golden.txt"


def run_doctor(cwd, python=sys.executable):
    return subprocess.run([python, str(SCRIPT)], cwd=cwd, capture_output=True, text=True, check=True).stdout


def sections_1_to_8(out):
    """Everything before the first section the refactor may add or extend."""
    for marker in ("== 9.", "== summary"):
        if marker in out:
            out = out.split(marker, 1)[0]
    return out


def summary_lines(out):
    return [l for l in out.split("== summary", 1)[1].splitlines() if l.strip()]


def old_interpreters():
    """Real interpreters older than 3.13 on this machine — a patched sys.version_info still parses on the new one."""
    found = {}
    for name in ("/usr/bin/python3", "python3.9", "python3.10", "python3.11", "python3.12"):
        path = shutil.which(name)
        if not path or Path(path).resolve() in found.values():
            continue
        probe = subprocess.run([path, "-c", "import sys; print(sys.version_info >= (3, 13))"],
                               capture_output=True, text=True)
        if probe.returncode == 0 and probe.stdout.strip() == "False":
            found[path] = Path(path).resolve()
    return list(found)


class GoldenTest(unittest.TestCase):
    def test_sections_1_to_8_match_the_pre_refactor_output(self):
        golden = GOLDEN.read_text(encoding="utf-8")
        out = run_doctor(CORPUS)
        self.assertEqual(sections_1_to_8(out), sections_1_to_8(golden))

    def test_summary_keeps_every_pre_refactor_total(self):
        golden = GOLDEN.read_text(encoding="utf-8")
        out = run_doctor(CORPUS)
        new = summary_lines(out)
        self.assertEqual(new[:len(summary_lines(golden))], summary_lines(golden))
        self.assertLessEqual(len(new) - len(summary_lines(golden)), 1)


class AffectsSectionTest(unittest.TestCase):
    """Section 9 runs on a copy, so the golden corpus itself never carries `Affects`."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        shutil.copytree(CORPUS, self.root / "repo")
        self.repo = self.root / "repo"
        adr = self.repo / "docs/adr/adr-003-unified-auth.md"
        text = adr.read_text(encoding="utf-8").replace(
            "## Context", "- **Affects:** src/** · lib/auth/**\n\n## Context", 1)
        adr.write_text(text, encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=self.repo, check=True)
        subprocess.run(["git", "add", "-A"], cwd=self.repo, check=True)

    def tearDown(self):
        shutil.rmtree(self.root)

    # Below 3.13 section 9 is skipped by design; test_section_9_skipped_with_a_note_on_old_python covers that.
    @unittest.skipUnless(sys.version_info >= (3, 13), "section 9 glob matching needs Python 3.13+")
    def test_dead_glob_reported_in_section_9_and_counted(self):
        out = run_doctor(self.repo)
        self.assertIn("== 9.", out)
        section = out.split("== 9.", 1)[1].split("== summary", 1)[0]
        self.assertIn("docs/adr/adr-003-unified-auth.md:5: dead glob 'lib/auth/**' matches no tracked file", section)
        self.assertNotIn("'src/**'", section)
        self.assertIn("  Affects findings: 1", summary_lines(out))

    def test_sections_1_to_8_unchanged_by_an_affects_line(self):
        golden = GOLDEN.read_text(encoding="utf-8")
        out = run_doctor(self.repo)
        # The copy is a git repo now: `.git` is skipped by walk(), the file count stays.
        self.assertEqual(sections_1_to_8(out), sections_1_to_8(golden))

    def test_section_9_skipped_with_a_note_on_old_python(self):
        probe = (
            "import runpy, sys\n"
            "sys.version_info = (3, 12, 0, 'final', 0)\n"
            f"sys.argv = [{str(SCRIPT)!r}]\n"
            f"runpy.run_path({str(SCRIPT)!r}, run_name='__main__')\n"
        )
        out = subprocess.run([sys.executable, "-c", probe], cwd=self.repo, capture_output=True, text=True).stdout
        section = out.split("== 9.", 1)[1].split("== summary", 1)[0]
        self.assertIn("skipped: Python 3.13+", section)
        self.assertEqual(sections_1_to_8(out), sections_1_to_8(GOLDEN.read_text(encoding="utf-8")))

    def test_sections_1_to_8_run_on_a_real_old_interpreter(self):
        pythons = old_interpreters()
        if not pythons:
            self.skipTest("no interpreter older than 3.13 on this machine")
        golden = sections_1_to_8(GOLDEN.read_text(encoding="utf-8"))
        for python in pythons:
            with self.subTest(python=python):
                out = run_doctor(self.repo, python=python)
                self.assertEqual(sections_1_to_8(out), golden)
                self.assertIn("skipped: Python 3.13+", out.split("== 9.", 1)[1].split("== summary", 1)[0])


def debt(*, closes="- **Closes when:** decision: product owner\n", affects="- **Affects:** src/**\n"):
    return (f"# Debt\n\n- **Next actor:** us\n{closes}{affects}- **Filed:** 2026-11-01\n- **Source:** review\n\n"
            "## Context\n\nWhy.\n")


class TechdebtSectionTest(unittest.TestCase):
    """Section 7 asks every open entry for the two fields /speckit-revision computes: `Closes when` and `Affects`."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "docs/techdebt").mkdir(parents=True)

    def tearDown(self):
        shutil.rmtree(self.root)

    def write(self, name, text):
        (self.root / "docs/techdebt" / name).write_text(text, encoding="utf-8")

    def section_7(self):
        out = run_doctor(self.root)
        return out.split("== 7.", 1)[1].split("== 8.", 1)[0]

    def test_complete_per_item_entries_pass_and_affects_none_is_accepted(self):
        self.write("2026-11-01-a.md", debt())
        self.write("2026-11-01-b.md", debt(affects="- **Affects:** none\n"))
        self.assertIn("(0)", self.section_7())

    def test_per_item_without_closes_when_and_affects(self):
        self.write("2026-11-01-a.md", debt(closes="", affects=""))
        section = self.section_7()
        self.assertIn("docs/techdebt/2026-11-01-a.md -> missing `- **Closes when:**`; missing `- **Affects:**`", section)
        self.assertIn("(1)", section)

    def test_fields_below_the_first_section_are_not_the_header(self):
        self.write("2026-11-01-a.md", debt(closes="", affects="") +
                   "\n- **Closes when:** decision: x\n- **Affects:** src/**\n")
        self.assertIn("missing `- **Closes when:**`; missing `- **Affects:**`", self.section_7())

    def test_a_per_item_field_below_the_first_section_is_missing(self):
        # /speckit-revision reads `Filed` from the header only; a later line would pass here and age nothing there.
        self.write("2026-11-01-a.md", debt().replace("- **Filed:** 2026-11-01\n", "")
                   .replace("## Context\n", "## Context\n\n- **Filed:** 2026-11-01\n"))
        section = self.section_7()
        self.assertIn("docs/techdebt/2026-11-01-a.md -> missing `- **Filed:**`", section)
        self.assertNotIn("Next actor", section)

    def test_affects_none_next_to_a_glob_is_a_grammar_error(self):
        self.write("2026-11-01-a.md", debt(affects="- **Affects:** none · src/**\n"))
        self.assertIn("docs/techdebt/2026-11-01-a.md -> `Affects` line 5: `none`", self.section_7())

    def test_affects_grammar_error_comes_from_adr_affects(self):
        self.write("2026-11-01-a.md", debt(affects="- **Affects:** /abs/** · lib/**\n"))
        section = self.section_7()
        self.assertIn("docs/techdebt/2026-11-01-a.md -> `Affects` line 5: "
                      "'/abs/**' starts with `/`; globs are relative to the repo root", section)
        self.assertNotIn("missing", section)

    def test_living_log_item_under_open_without_fields(self):
        self.write("2026-11-01-log.md", "# Import log\n\n## Open\n\n### Retry storm\n\n- **Next actor:** us\n\nText.\n\n"
                                        "### Fine one\n\n- **Closes when:** decision: x\n- **Affects:** none\n\n"
                                        "## Closed\n\n### Old one\n\nNo fields at all.\n")
        section = self.section_7()
        self.assertIn("docs/techdebt/2026-11-01-log.md -> `### Retry storm` (line 5): missing `- **Closes when:**`; "
                      "`### Retry storm` (line 5): missing `- **Affects:**`", section)
        self.assertNotIn("Fine one", section)
        self.assertNotIn("Old one", section)
        self.assertNotIn("Next actor", section, "a living log is not asked for the per-item fields")

    def test_living_log_item_under_closed_without_fields_is_not_a_finding(self):
        self.write("2026-11-01-log.md", "# Import log\n\n## Open\n\n## Closed\n\n### Old one\n\nNo fields at all.\n")
        self.assertIn("(0)", self.section_7())

    def test_closes_when_that_does_not_parse_is_reported_as_revision_would_read_it(self):
        cases = {
            "когда-нибудь": "kind is none of after / event / measure / decision: 'когда-нибудь'",
            "event: token rotated": "`event:` has no command in backticks after ` — `",
            "after: ADR-012": "`after:` takes a package `specs/NNN-slug`, got 'ADR-012'",
            "decision:": "`decision:` does not name whose decision is awaited",
        }
        for value, message in cases.items():
            with self.subTest(value):
                self.write("2026-11-01-a.md", debt(closes=f"- **Closes when:** {value}\n"))
                section = self.section_7()
                self.assertIn(f"docs/techdebt/2026-11-01-a.md -> `Closes when` line 4: {message}", section)
                self.assertNotIn("missing", section)

    def test_a_second_closes_when_line_is_reported(self):
        self.write("2026-11-01-a.md", debt(closes="- **Closes when:** decision: us\n- **Closes when:** decision: them\n"))
        self.assertIn("`Closes when` line 5: second `Closes when` line", self.section_7())

    def test_living_log_item_with_closes_when_that_does_not_parse(self):
        self.write("2026-11-01-log.md", "# Log\n\n## Open\n\n### Retry storm\n\n- **Closes when:** soon\n- **Affects:** none\n")
        self.assertIn("-> `### Retry storm` (line 5): `Closes when` line 7: kind is none of", self.section_7())

    def test_a_section_that_only_starts_with_open_does_not_make_a_living_log(self):
        self.write("2026-11-01-a.md", debt(closes="", affects="").replace("## Context", "## Open questions\n\n### Which"))
        self.assertIn("missing `- **Closes when:**`", self.section_7())

    def test_a_deeper_open_heading_does_not_make_a_living_log(self):
        # Same reading as revision.py: only a `## Open` / `## Closed` section makes a log.
        self.write("2026-11-01-a.md", debt(closes="", affects="").replace("## Context", "### Open questions"))
        self.assertIn("missing `- **Closes when:**`", self.section_7())


if __name__ == "__main__":
    unittest.main()
