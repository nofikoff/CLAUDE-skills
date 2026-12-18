"""SKILL.md says where the wiki address and the token come from, and which README section explains it.

The check a reader runs: grep -n 'BOOKSTACK_URL|Address and token|§Token' over SKILL.md and README.md.
The order itself (environment, then ~/.claude/.env; the address resolved apart from the token) is executed by
test_upload.BaseUrlTest; this file holds the text to it and runs without the markdown package, on Python 3.9 too.
"""
import re
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]


def headings(text):
    return {match.group(1).strip() for match in re.finditer(r"^#{1,6}\s+(.+?)\s*$", text, re.M)}


class SkillDocTest(unittest.TestCase):
    def setUp(self):
        self.skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.readme = (SKILL / "README.md").read_text(encoding="utf-8")

    def test_description_names_the_address_key_and_the_order(self):
        description = next(line for line in self.skill.splitlines() if line.startswith("description:"))
        self.assertIn("`BOOKSTACK_URL`", description)
        self.assertIn("environment, then ~/.claude/.env", description)

    def test_body_says_the_address_is_resolved_apart_from_the_token(self):
        flat = " ".join(self.skill.split())
        self.assertIn("from the environment, then from `~/.claude/.env`", flat)
        self.assertIn("resolves the address on its own, apart from the token", flat)

    def test_failure_line_for_a_rejected_token_names_both_sources(self):
        line = next(line for line in self.skill.splitlines() if line.startswith("- `HTTP 401/403`"))
        self.assertIn("environment or `~/.claude/.env`", line)

    def test_every_readme_section_it_cites_exists(self):
        cited = [name.strip() for name in re.findall(r"README\.md §([^.;,)\n]+)", self.skill)]
        self.assertIn("Address and token", cited)
        self.assertNotIn("Token", cited)
        for name in cited:
            self.assertIn(name, headings(self.readme), f"SKILL.md cites README.md §{name}")

    def test_readme_section_states_the_same_order(self):
        section = self.readme.split("\n## Address and token\n", 1)[1].split("\n## ", 1)[0]
        flat = " ".join(section.split())
        self.assertIn("`BOOKSTACK_URL` comes from env, then the same `--env-file`", flat)
        self.assertIn("not bound to where the token came from", flat)
        self.assertIn("`/wiki` passes no flags, so both follow one order, env then `~/.claude/.env`", flat)


if __name__ == "__main__":
    unittest.main()
