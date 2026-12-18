"""State directory layout and config.json of the Duet mailbox (tasks.md T002, data-model.md §config.json)."""
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from duet_mailbox import config  # noqa: E402


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


class StateDirTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="duet-config-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def test_env_variable_names_the_state_dir(self):
        with mock.patch.dict(os.environ, {"DUET_MAILBOX_HOME": str(self.tmp / "state")}):
            self.assertEqual(config.state_dir(), self.tmp / "state")

    def test_default_state_dir_is_under_claude_home(self):
        env = {k: v for k, v in os.environ.items() if k != "DUET_MAILBOX_HOME"}
        env["HOME"] = str(self.tmp)
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(config.state_dir(), self.tmp / ".claude" / "duet-mailbox")

    def test_layout_of_the_state_dir(self):
        layout = config.paths(self.tmp)
        self.assertEqual(layout.home, self.tmp)
        self.assertEqual(layout.db, self.tmp / "mailbox.db")
        self.assertEqual(layout.spool, self.tmp / "spool")
        self.assertEqual(layout.sock, self.tmp / "hook.sock")
        self.assertEqual(layout.config, self.tmp / "config.json")
        self.assertEqual(layout.logs, self.tmp / "logs")
        self.assertEqual(layout.tunnel_config, self.tmp / "cloudflared.yml")

    def test_ensure_creates_the_dir_owner_only_under_a_loose_umask(self):
        home = self.tmp / "state"
        old = os.umask(0o022)
        try:
            layout = config.ensure_state_dir(home)
        finally:
            os.umask(old)
        for path in (layout.home, layout.spool, layout.logs):
            self.assertTrue(path.is_dir(), path)
            self.assertEqual(mode(path), 0o700, path)

    def test_ensure_narrows_an_existing_dir_to_owner_only(self):
        home = self.tmp / "state"
        home.mkdir()
        os.chmod(home, 0o755)
        config.ensure_state_dir(home)
        self.assertEqual(mode(home), 0o700)


class ConfigFileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="duet-config-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.path = self.tmp / "config.json"

    def test_defaults(self):
        settings = config.Config()
        self.assertIsNone(settings.token)
        self.assertIsNone(settings.host)
        self.assertEqual(settings.port, 8932)

    def test_save_writes_owner_only_and_load_reads_it_back(self):
        settings = config.Config(token="t-1", host="duet-mailbox.example.com", tunnel_name="duet-mailbox",
                                 credentials_file="/x/creds.json", uv="/bin/uv", gitleaks="/bin/gitleaks",
                                 cloudflared="/bin/cloudflared")
        old = os.umask(0o022)
        try:
            config.save(settings, self.path)
        finally:
            os.umask(old)
        self.assertEqual(mode(self.path), 0o600)
        self.assertEqual(config.load(self.path), settings)
        self.assertEqual(json.loads(self.path.read_text())["port"], 8932)

    def test_save_replaces_atomically_and_leaves_no_temp_file(self):
        config.save(config.Config(token="t-1"), self.path)
        inode = self.path.stat().st_ino
        config.save(config.Config(token="t-2"), self.path)
        self.assertNotEqual(self.path.stat().st_ino, inode)
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), ["config.json"])

    def test_load_refuses_a_file_wider_than_0600_and_says_why(self):
        config.save(config.Config(token="t-1"), self.path)
        os.chmod(self.path, 0o644)
        with self.assertRaises(config.ConfigError) as caught:
            config.load(self.path)
        self.assertIn("0644", str(caught.exception))
        self.assertIn("0600", str(caught.exception))
        self.assertNotIn("t-1", str(caught.exception))

    def test_load_accepts_a_narrower_mode(self):
        config.save(config.Config(token="t-1"), self.path)
        os.chmod(self.path, 0o400)
        self.assertEqual(config.load(self.path).token, "t-1")

    def test_load_rejects_malformed_content_without_echoing_it(self):
        self.path.write_text('{"token": "t-secret", "port": "eighty"}')
        os.chmod(self.path, 0o600)
        with self.assertRaises(config.ConfigError) as caught:
            config.load(self.path)
        self.assertNotIn("t-secret", str(caught.exception))
        self.path.write_text("not json t-secret")
        with self.assertRaises(config.ConfigError) as caught:
            config.load(self.path)
        self.assertNotIn("t-secret", str(caught.exception))

    def test_load_of_a_missing_file_is_a_config_error(self):
        with self.assertRaises(config.ConfigError):
            config.load(self.path)


class TokenReaderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="duet-config-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.path = self.tmp / "config.json"

    def test_rotation_takes_effect_without_restart(self):
        config.save(config.Config(token="old"), self.path)
        reader = config.token_reader(self.path)
        self.assertEqual(reader(), "old")
        config.save(config.Config(token="new"), self.path)
        self.assertEqual(reader(), "new")

    def test_an_unchanged_file_is_not_read_again(self):
        config.save(config.Config(token="old"), self.path)
        reader = config.token_reader(self.path)
        self.assertEqual(reader(), "old")
        before = self.path.stat()
        # Same inode, same mode, mtime put back: the reader must keep the value it has.
        with open(self.path, "r+", encoding="utf-8") as handle:
            text = handle.read().replace('"old"', '"xyz"')
            handle.seek(0)
            handle.write(text)
        os.utime(self.path, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.assertEqual(reader(), "old")

    def test_a_file_made_wider_than_0600_stops_authorising(self):
        config.save(config.Config(token="old"), self.path)
        reader = config.token_reader(self.path)
        self.assertEqual(reader(), "old")
        os.chmod(self.path, 0o644)
        self.assertIsNone(reader())
        self.assertIn("0644", reader.error)

    def test_a_missing_file_authorises_nothing(self):
        reader = config.token_reader(self.path)
        self.assertIsNone(reader())
        config.save(config.Config(token="late"), self.path)
        self.assertEqual(reader(), "late")


if __name__ == "__main__":
    unittest.main()
