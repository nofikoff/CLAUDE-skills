"""The scripts run on the system Python (ADR-012): no syntax newer than 3.9, and a real run on /usr/bin/python3.

Run: pytest ~/.claude/skills/product-baseline/tests -q
"""
import re
import subprocess
import unittest
from pathlib import Path

from common import FIX_REFS, FIXTURES, SCRIPTS, TODAY, read, run

SYSTEM = Path("/usr/bin/python3")


def system_version():
    if not SYSTEM.is_file():
        return None
    out = subprocess.run([str(SYSTEM), "-c", "import sys; print(sys.version_info[:2])"], capture_output=True, text=True)
    return out.stdout.strip()


class SyntaxTest(unittest.TestCase):
    def test_no_post_39_syntax(self):
        for path in SCRIPTS.glob("*.py"):
            text = read(path)
            self.assertNotRegex(text, r"^\s*match\s+\S.*:\s*$", path.name)
            self.assertNotRegex(text, r"slots\s*=\s*True", path.name)
            self.assertNotRegex(text, r":\s*[A-Za-z_\[\]]+\s*\|\s*None", path.name)
            self.assertNotRegex(text, r"->\s*[A-Za-z_\[\]]+\s*\|\s*None", path.name)


class SystemPythonTest(unittest.TestCase):
    def setUp(self):
        if system_version() is None:
            self.skipTest("нет /usr/bin/python3")

    def test_every_script_runs(self):
        calls = [
            ("freshness.py", "--refs", FIX_REFS, "--today", TODAY),
            ("kickoff_plan.py", "--profile", FIXTURES / "profiles" / "full.md", "--refs", FIX_REFS, "--today", TODAY),
            ("product_baseline_status.py", "--root", FIXTURES / "repos" / "planned", "--refs", FIX_REFS,
             "--today", TODAY),
            ("kickoff_plan.py", "--profile", FIXTURES / "profiles" / "subglish.md", "--today", TODAY),
        ]
        for script, *args in calls:
            out = run(script, *args, python=str(SYSTEM))
            self.assertEqual(out.returncode, 0, f"{script} on {system_version()}: {out.stderr}")
            self.assertTrue(out.stdout.strip(), script)


if __name__ == "__main__":
    unittest.main()
