import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import claude_env  # noqa: E402


class ClaudeEnvTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.file = self.tmp / ".env"
        self.file.write_text('# comment\n\nA=1\nB = "two"\nC=\'x=y\'\nbroken line\n', encoding="utf-8")

    def test_read_parses_quotes_comments_and_equals_in_value(self):
        self.assertEqual(claude_env.read(self.file), {"A": "1", "B": "two", "C": "x=y"})

    def test_missing_file_is_empty(self):
        self.assertEqual(claude_env.read(self.tmp / "absent"), {})

    def test_environment_wins_over_file(self):
        with mock.patch.dict(os.environ, {"A": "env"}):
            self.assertEqual(claude_env.get("A", self.file), "env")

    def test_file_used_when_environment_empty(self):
        with mock.patch.dict(os.environ, {"A": ""}):
            self.assertEqual(claude_env.get("A", self.file), "1")

    def test_unknown_key_is_empty(self):
        self.assertEqual(claude_env.get("NOPE", self.file), "")

    def test_default_file_is_repo_root(self):
        self.assertEqual(claude_env.ENV_FILE, Path(claude_env.__file__).resolve().parents[1] / ".env")


if __name__ == "__main__":
    unittest.main()
