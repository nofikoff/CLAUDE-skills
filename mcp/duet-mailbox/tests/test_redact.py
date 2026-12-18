"""Secret redaction before the journal (tasks.md T005, FR-010, SC-010, research.md R6).

Real gitleaks with the repository's .gitleaks.toml; every secret is generated at run time, so this file
itself carries none for the commit hooks to find.
"""
import asyncio
import base64
import os
import secrets
import shutil
import string
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from duet_mailbox.redact import NOT_RECORDED, RedactionError, Redactor  # noqa: E402

REPO = Path(__file__).resolve().parents[3]
GITLEAKS_CONFIG = REPO / ".gitleaks.toml"
GITLEAKS = shutil.which("gitleaks") or "/opt/homebrew/bin/gitleaks"


def github_token() -> str:
    return "ghp_" + "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(36))


def aws_key() -> str:
    return "AKIA" + "".join(secrets.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ234567") for _ in range(16))


class RedactCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="duet-redact-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.top = self.tmp / "top"
        self.top.mkdir()
        patcher = mock.patch.dict(os.environ, {k: v for k, v in os.environ.items() if k != "LEAKSCAN_SECRETS"},
                                  clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def redactor(self, gitleaks=GITLEAKS, **kwargs) -> Redactor:
        kwargs.setdefault("config", GITLEAKS_CONFIG)
        kwargs.setdefault("secrets_top", self.top)
        return Redactor(gitleaks, **kwargs)

    def secrets_file(self, body: str, name: str = ".duet-test-keys") -> Path:
        path = self.top / name
        path.write_text(body, encoding="utf-8")
        os.chmod(path, 0o600)
        return path

    def fake_gitleaks(self, body: str) -> str:
        path = self.tmp / "fake-gitleaks"
        path.write_text("#!/bin/sh\ncat > /dev/null\n" + body, encoding="utf-8")
        os.chmod(path, 0o755)
        return str(path)


class DetectionTest(RedactCase):
    async def test_github_token_is_cut_and_the_marker_names_the_rule_only(self):
        token = github_token()
        out = await self.redactor().redact(f"вот токен {token} и дальше")
        self.assertEqual(out, "вот токен [секрет вырезан: github-pat] и дальше")

    async def test_aws_access_key_is_cut(self):
        key = aws_key()
        out = await self.redactor().redact(f"aws {key}\nвторая строка")
        self.assertNotIn(key, out)
        self.assertIn("[секрет вырезан: aws-access-token]", out)
        self.assertIn("вторая строка", out)

    async def test_every_occurrence_is_cut(self):
        token = github_token()
        out = await self.redactor().redact(f"{token} и снова {token}")
        self.assertNotIn(token, out)
        self.assertEqual(out.count("[секрет вырезан: github-pat]"), 2)

    async def test_value_of_a_local_secrets_file_is_cut(self):
        value = "zq" + secrets.token_hex(12)
        self.secrets_file(f"MY_KEY={value}\n")
        out = await self.redactor().redact(f"значение {value} внутри")
        self.assertEqual(out, "значение [секрет вырезан: local-secret] внутри")

    async def test_all_three_kinds_together_leave_no_value(self):
        token, key, value = github_token(), aws_key(), "zq" + secrets.token_hex(12)
        self.secrets_file(f"MY_KEY={value}\n")
        out = await self.redactor().redact(f"{token}\n{key}\n{value}\n")
        for secret in (token, key, value):
            self.assertNotIn(secret, out)

    async def test_overlapping_values_leave_no_fragment(self):
        token = github_token()
        local = "wrap" + token[:20]  # a local value that overlaps the head of the token
        self.secrets_file(f"MY_KEY={local}\n")
        out = await self.redactor().redact(f"x wrap{token} y")
        self.assertNotIn(token[:20], out)
        self.assertNotIn(token[20:], out)
        self.assertNotIn("wrap", out)

    async def test_allow_comment_in_the_text_does_not_suppress_the_cut(self):
        token = github_token()
        out = await self.redactor().redact(f"{token} # gitleaks:allow")
        self.assertNotIn(token, out)

    async def test_a_secret_found_only_after_decoding_blanks_its_line(self):
        token = github_token()
        encoded = base64.b64encode(f"token={token}".encode()).decode()
        out = await self.redactor().redact(f"первая\nblob {encoded} end\nтретья")
        self.assertEqual(out, "первая\n[секрет вырезан: github-pat]\nтретья")

    async def test_clean_text_is_unchanged(self):
        text = "обычный запрос без секретов"
        self.assertEqual(await self.redactor().redact(text), text)

    async def test_calls_run_in_parallel(self):
        # A barrier, not a stopwatch: each fake answers only once all four have started, so calls made one
        # after another would time out, however loaded the machine is.
        started = self.tmp / "started"
        started.mkdir()
        redactor = self.redactor(self.fake_gitleaks(
            f'/usr/bin/touch "{started}/$$"\n'
            "i=0\n"
            f'while [ "$(/bin/ls "{started}" | /usr/bin/wc -l)" -lt 4 ] && [ $i -lt 400 ]; do\n'
            "  /bin/sleep 0.05; i=$((i+1))\n"
            "done\n"
            f'[ "$(/bin/ls "{started}" | /usr/bin/wc -l)" -ge 4 ] || exit 1\n'
            "echo '[]'\n"), timeout=30)
        results = await asyncio.gather(*(redactor.redact(f"текст {n}") for n in range(4)))
        self.assertEqual(results, [f"текст {n}" for n in range(4)])


class FailureTest(RedactCase):
    async def test_missing_binary(self):
        with self.assertRaises(RedactionError):
            await self.redactor(str(self.tmp / "no-such-gitleaks")).redact("текст")

    async def test_no_binary_configured(self):
        with self.assertRaises(RedactionError):
            await self.redactor(None).redact("текст")

    async def test_timeout(self):
        redactor = self.redactor(self.fake_gitleaks("sleep 10\necho '[]'\n"), timeout=0.3)
        started = time.monotonic()
        with self.assertRaises(RedactionError):
            await redactor.redact("текст")
        self.assertLess(time.monotonic() - started, 5)  # the fake's sleep child would hold the pipes 10 s

    async def test_error_exit_code(self):
        with self.assertRaises(RedactionError):
            await self.redactor(config=self.tmp / "missing.toml").redact("текст")

    async def test_unparseable_report(self):
        with self.assertRaises(RedactionError):
            await self.redactor(self.fake_gitleaks("echo 'not json'\n")).redact("текст")

    async def test_unreadable_secrets_file(self):
        path = self.secrets_file(f"MY_KEY=zq{secrets.token_hex(12)}\n")
        os.chmod(path, 0o000)
        with self.assertRaises(RedactionError):
            await self.redactor().redact("текст")

    def test_marker_for_unrecorded_text(self):
        self.assertEqual(NOT_RECORDED, "[не записано: ошибка фильтра секретов]")


class RefreshTest(RedactCase):
    async def test_local_values_are_reread_once_an_hour(self):
        first, second = "zq" + secrets.token_hex(12), "zq" + secrets.token_hex(12)
        path = self.secrets_file(f"MY_KEY={first}\n")
        now = [1000.0]
        redactor = self.redactor(clock=lambda: now[0])
        self.assertNotIn(first, await redactor.redact(first))
        path.write_text(f"MY_KEY={second}\n", encoding="utf-8")
        now[0] += 60
        self.assertIn(second, await redactor.redact(second))
        now[0] += 3600
        self.assertNotIn(second, await redactor.redact(second))


if __name__ == "__main__":
    unittest.main()
