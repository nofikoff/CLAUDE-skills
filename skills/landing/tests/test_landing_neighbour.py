"""Tests for the link of landing_status.py with its neighbour skill /seo.

Run: python3 -m unittest discover -s ~/.claude/skills/landing/tests -v

Both status scripts are copied into a throwaway skills/ tree, so each finds its neighbour next to itself; a fake
neighbour is a file at the same path. The helper is a copy of the one in the /seo tests: the suites do not import
each other, as the skills do not (ADR-017).
"""
import json
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from test_landing_status import Project

SKILLS = Path(__file__).resolve().parent.parent.parent
TODAY = "2026-10-12"
NOTE = "Соседний скилл: /seo недоступен — "

FAKE = """import json, sys, time
if {marker!r}:
    open({marker!r}, "w").write("called")
if {argv_file!r}:
    open({argv_file!r}, "w").write(json.dumps([sys.executable] + sys.argv[1:]))
sys.stderr.write({stderr!r})
time.sleep({sleep!r})
sys.stdout.write({next_line!r})
sys.exit({code!r})
"""


def install(dest):
    """<dest>/skills/{seo,landing}/scripts, copied without the bytecode of another interpreter."""
    for name in ("seo", "landing"):
        shutil.copytree(SKILLS / name / "scripts", dest / "skills" / name / "scripts",
                        ignore=shutil.ignore_patterns("__pycache__"))
    return dest / "skills"


def fake_seo(skills, next_line="/seo domain\n", code=0, sleep=0, stderr="", marker="", argv_file=""):
    path = skills / "seo" / "scripts" / "seo_status.py"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(FAKE.format(next_line=next_line, code=code, sleep=sleep, stderr=stderr, marker=marker, argv_file=argv_file),
                    encoding="utf-8")


def without_neighbour(out):
    """The status minus its last line when that is the neighbour's: everything else must not depend on the neighbour."""
    lines = out.rstrip("\n").split("\n")
    if lines[-1].startswith("Соседний скилл:"):
        lines.pop()
        if lines and lines[-1] == "":
            lines.pop()
    return "\n".join(lines) + "\n"


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()
        self.skills = install(self.tmp / "install")
        self.p = Project(self.tmp / "proj")

    def tearDown(self):
        self._tmp.cleanup()

    def landing(self, *args):
        script = self.skills / "landing" / "scripts" / "landing_status.py"
        cmd = [sys.executable, str(script), "--root", str(self.p.path), "--today", TODAY, *args]
        r = subprocess.run(cmd, cwd=self.p.path, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def baseline(self):
        """The status next to a healthy neighbour."""
        fake_seo(self.skills)
        return without_neighbour(self.landing())


class NeighbourLineTest(Base):
    def test_a_healthy_seo_names_its_next_command_on_the_last_line(self):
        out = self.landing()
        self.assertTrue(out.endswith("\n\nСледующая команда: `/landing audit <page>`\n\nСоседний скилл: /seo domain\n"), out)

    def test_the_line_is_the_neighbours_line_unchanged(self):
        fake_seo(self.skills, next_line="/seo article service-a-pain\n")
        self.assertTrue(self.landing().endswith("\n\nСоседний скилл: /seo article service-a-pain\n"))
        fake_seo(self.skills, next_line="/seo: цепочка пройдена; links — по решению автора\n")
        self.assertTrue(self.landing().endswith("\n\nСоседний скилл: /seo: цепочка пройдена; links — по решению автора\n"))

    def test_the_neighbour_gets_next_with_the_same_root_date_and_interpreter(self):
        argv = self.tmp / "argv.json"
        fake_seo(self.skills, argv_file=str(argv))
        self.landing()
        self.assertEqual(json.loads(argv.read_text(encoding="utf-8")),
                         [sys.executable, "--next", "--root", str(self.p.path), "--today", TODAY])


class NeighbourFailureTest(Base):
    """A neighbour that is missing, crashes, hangs or answers off-format costs /landing its last line and nothing else."""

    def last_line(self, out):
        return out.rstrip("\n").split("\n")[-1]

    def test_each_failure_names_its_reason_and_leaves_the_rest_of_the_status_as_it_was(self):
        baseline = self.baseline()
        cases = [
            ("exit 1", dict(code=1), "завершился с кодом 1"),
            ("exit 2 with a fine line", dict(code=2, next_line="/seo core\n"), "завершился с кодом 2"),
            ("two lines", dict(next_line="/seo core\n/seo map\n"), "ответ не по формату"),
            ("empty output", dict(next_line=""), "ответ не по формату"),
            ("blank line", dict(next_line="\n"), "ответ не по формату"),
            ("whitespace only", dict(next_line="  \n"), "ответ не по формату"),
            ("blank line before the text", dict(next_line="\n/seo core\n"), "ответ не по формату"),
            ("not installed", None, "не установлен"),
        ]
        for name, kw, reason in cases:
            with self.subTest(name):
                if kw is None:
                    shutil.rmtree(self.skills / "seo")
                else:
                    fake_seo(self.skills, **kw)
                out = self.landing()
                self.assertEqual(self.last_line(out), NOTE + reason)
                self.assertEqual(without_neighbour(out), baseline)

    def test_a_hanging_neighbour_is_cut_off_at_five_seconds(self):
        baseline = self.baseline()
        fake_seo(self.skills, sleep=10)
        t = time.monotonic()
        out = self.landing()
        self.assertLess(time.monotonic() - t, 7)
        self.assertEqual(self.last_line(out), NOTE + "не ответил за 5 с")
        self.assertEqual(without_neighbour(out), baseline)

    def test_stderr_of_the_neighbour_is_not_printed(self):
        fake_seo(self.skills, stderr="SECRET-STDERR")
        self.assertNotIn("SECRET-STDERR", self.landing())
        fake_seo(self.skills, stderr="SECRET-STDERR", code=1)
        self.assertNotIn("SECRET-STDERR", self.landing())

    def test_next_and_handoffs_do_not_call_the_neighbour(self):
        marker = self.tmp / "called"
        fake_seo(self.skills, marker=str(marker))
        self.assertEqual(self.landing("--next"), "/landing audit <page>\n")
        self.assertEqual(self.landing("--handoffs"), "")
        self.assertFalse(marker.exists())
        self.landing()
        self.assertTrue(marker.exists(), "the full status is the one that calls the neighbour")


class MobileAppBoundaryTest(unittest.TestCase):
    """/mobile-app is the second neighbour: a zone boundary named both ways, with no status-level call between them."""

    def setUp(self):
        from test_skeleton import CONTRACT, SKILL_MD, frontmatter, section
        self.skill = SKILL_MD.read_text(encoding="utf-8")
        self.description = frontmatter(self.skill)
        self.routing = section(self.skill, "Routing")
        self.boundary = section(CONTRACT.read_text(encoding="utf-8"), "Boundary")
        self.neighbour = SKILLS / "mobile-app"

    def test_landing_names_the_mobile_app_command_before_the_mode_lookup(self):
        self.assertIn("/mobile-app", self.description)
        self.assertIn("/mobile-app audit <screen|flow>", self.routing)
        self.assertLess(self.routing.index("**A request from the `/mobile-app` zone**"),
                        self.routing.index("**A mode from the table**"))
        self.assertIn("../mobile-app/references/contract.md#boundary", self.routing)

    def test_the_contract_bullet_keeps_the_web_page_here_and_links_the_neighbour(self):
        self.assertIn("`/mobile-app audit <screen|flow>`", self.boundary)
        self.assertIn("веб-страница на экране телефона остаётся здесь", self.boundary)
        self.assertIn("../../mobile-app/references/contract.md#boundary", self.boundary)

    def test_the_neighbour_names_landing_back(self):
        if not (self.neighbour / "SKILL.md").is_file():
            self.skipTest("/mobile-app is not installed next to /landing")
        skill = (self.neighbour / "SKILL.md").read_text(encoding="utf-8")
        contract = (self.neighbour / "references" / "contract.md").read_text(encoding="utf-8")
        self.assertIn("**A request from the `/landing` zone**", skill)
        self.assertIn("/landing audit <page>", contract)

    def test_the_status_script_does_not_call_mobile_app(self):
        source = (SKILLS / "landing" / "scripts" / "landing_status.py").read_text(encoding="utf-8")
        for name in ("mobile-app", "mobile_app"):
            self.assertNotIn(name, source)


class ProductBaselineBoundaryTest(unittest.TestCase):
    """/product-baseline is the third neighbour: a zone boundary named both ways, with no status-level call."""

    def setUp(self):
        from test_skeleton import CONTRACT, SKILL_MD, frontmatter, section
        self.skill = SKILL_MD.read_text(encoding="utf-8")
        self.description = frontmatter(self.skill)
        self.routing = section(self.skill, "Routing")
        self.boundary = section(CONTRACT.read_text(encoding="utf-8"), "Boundary")
        self.neighbour = SKILLS / "product-baseline"

    def test_landing_names_the_product_baseline_command_before_the_mode_lookup(self):
        self.assertIn("/product-baseline", self.description)
        self.assertIn("/product-baseline kickoff", self.routing)
        self.assertLess(self.routing.index("**A request from the `/product-baseline` zone**"),
                        self.routing.index("**A mode from the table**"))
        self.assertIn("../product-baseline/references/contract.md#boundary", self.routing)

    def test_the_contract_bullet_keeps_landing_contact_channels_here(self):
        self.assertIn("`/product-baseline kickoff`", self.boundary)
        self.assertIn("каналы связи и формы на посадочной странице бизнеса остаются здесь", self.boundary)
        self.assertIn("../../product-baseline/references/contract.md#boundary", self.boundary)

    def test_the_neighbour_names_landing_back(self):
        if not (self.neighbour / "SKILL.md").is_file():
            self.skipTest("/product-baseline is not installed next to /landing")
        contract = (self.neighbour / "references" / "contract.md").read_text(encoding="utf-8")
        self.assertIn("/landing audit <page>", contract)

    def test_the_status_script_does_not_call_product_baseline(self):
        source = (SKILLS / "landing" / "scripts" / "landing_status.py").read_text(encoding="utf-8")
        for name in ("product-baseline", "product_baseline"):
            self.assertNotIn(name, source)


if __name__ == "__main__":
    unittest.main()
