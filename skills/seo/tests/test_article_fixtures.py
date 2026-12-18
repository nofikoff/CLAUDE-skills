"""Tests for article_fixtures.py — run: python3 -m unittest discover -s ~/.claude/skills/seo/tests -v"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "seo_map.py"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "scripts"))
import article_fixtures  # noqa: E402
import core_file  # noqa: E402
import serp_file  # noqa: E402


class ArticleFixtureTest(unittest.TestCase):
    """The project of the article mode's tests (article_fixtures.py) is sound for the readers it feeds."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        article_fixtures.make_project(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def test_map_passes_the_map_check(self):
        cmd = [sys.executable, str(SCRIPT), "check", "--root", str(self.root), "--today", article_fixtures.TODAY]
        r = subprocess.run(cmd, capture_output=True, text=True, cwd=self.root)
        self.assertEqual((r.returncode, r.stdout), (0, "страниц: 4 (опубликовано: 3), связей: 4\n"), r.stderr)

    def test_core_and_snapshot_pass_their_readers(self):
        core = core_file.read(self.root)
        self.assertEqual((core.state, core.findings), ("rows", []))
        self.assertEqual(sorted(core.pairs), [("main", "ru"), ("obzory", "ru"), ("smart-tv", "ru")])
        snap = serp_file.read(self.root / article_fixtures.SNAPSHOT_REL)
        self.assertEqual(snap.findings, [])
        self.assertIn(article_fixtures.PAA_QUESTION, snap.data["paa"])


if __name__ == "__main__":
    unittest.main()
