"""Tests for psi_fetch.py with urllib.request.urlopen patched — run: python3 -m unittest discover -s ~/.claude/skills/landing/tests -v"""
import contextlib
import io
import json
import os
import socket
import sys
import tempfile
import unittest
import urllib.error
import urllib.parse
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
TODAY = "2026-10-13"
KEY = "AIzaSyTEST-key_0123456789abcdefghijklm"
URL = "https://www.example.com/"
SAVED = "docs/_local/landing/psi/2026-10-13-home-uk-mobile.json"
ASK = "нужно от автора: положи ключ PSI в ~/.claude/.psi-key, chmod 600"
FIELD = {"lighthouseResult": {"audits": {"largest-contentful-paint": {"numericValue": 2400}}},
         "loadingExperience": {"metrics": {"LARGEST_CONTENTFUL_PAINT_MS": {"percentile": 2100}}}}
LAB_ONLY = {"lighthouseResult": {"audits": {}}, "loadingExperience": {"id": URL}}


def psi_fetch():
    """The script as a module; imported lazily so a missing script fails the tests that need it."""
    sys.path.insert(0, str(SCRIPTS))
    import psi_fetch as module
    return module


def answering(payload, status=200):
    """An urlopen stand-in that answers with `payload` — a dict as JSON, bytes as they are."""
    body = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
    resp = mock.MagicMock()
    resp.status = status
    resp.read.return_value = body
    resp.__enter__.return_value = resp
    return mock.Mock(return_value=resp)


def failing(code, payload):
    """An urlopen stand-in that raises HTTPError as urllib does: the request URL in the error, the API body in fp."""
    def raise_error(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, code, "error", {}, io.BytesIO(json.dumps(payload).encode("utf-8")))
    return mock.Mock(side_effect=raise_error)


class PsiFetchTest(unittest.TestCase):
    def setUp(self):
        self.module = psi_fetch()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name).resolve()
        self.root = self.tmp / "proj"
        self.root.mkdir()
        self.key_file = self.tmp / "home" / ".psi-key"
        env = mock.patch.dict(os.environ, {"CLAUDE_PSI_KEY_FILE": str(self.key_file)})
        env.start()
        self.addCleanup(env.stop)

    def put_key(self, text=KEY + "\n"):
        self.key_file.parent.mkdir(parents=True, exist_ok=True)
        self.key_file.write_text(text, encoding="utf-8")

    def run_psi(self, urlopen=None, **args):
        """(exit code, stdout, stderr, the urlopen stand-in); with no stand-in a network call fails the test."""
        opts = {"url": URL, "page": "home", "lang": "uk", "strategy": "mobile", **args}
        argv = [x for k, v in opts.items() for x in (f"--{k}", v)] + ["--root", str(self.root), "--today", TODAY]
        opened = urlopen or mock.Mock(side_effect=AssertionError("no request expected"))
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("urllib.request.urlopen", opened), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = self.module.main(argv)
            except SystemExit as e:
                code = e.code
        return code, out.getvalue(), err.getvalue(), opened

    def written(self):
        return sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*") if p.is_file())

    def assertNoKey(self, *texts):
        for text in texts:
            self.assertNotIn(KEY, text)

    def test_a_response_with_lighthouse_is_saved_and_the_field_data_named(self):
        self.put_key()
        code, out, err, opened = self.run_psi(answering(FIELD))
        self.assertEqual(code, 0, err)
        self.assertEqual(self.written(), [SAVED])
        self.assertEqual(json.loads((self.root / SAVED).read_text(encoding="utf-8")), FIELD)
        self.assertEqual(out.splitlines(), [f"ответ: {SAVED}", "полевые данные: есть"])
        self.assertNoKey(out, err)

    def test_the_request_carries_the_key_in_a_header_and_not_in_the_url(self):
        self.put_key()
        _, _, _, opened = self.run_psi(answering(FIELD), strategy="desktop")
        (req,), kwargs = opened.call_args
        self.assertEqual(req.get_header("X-goog-api-key"), KEY)
        self.assertNotIn(KEY, req.full_url)
        address = urllib.parse.urlsplit(req.full_url)
        self.assertEqual(f"{address.scheme}://{address.netloc}{address.path}",
                         "https://www.googleapis.com/pagespeedonline/v5/runPagespeed")
        self.assertEqual(urllib.parse.parse_qs(address.query),
                         {"url": [URL], "strategy": ["desktop"], "category": ["performance"]})
        self.assertEqual(self.module.TIMEOUT_SECONDS, 60)
        self.assertEqual(kwargs.get("timeout"), 60)

    def test_lab_data_only_is_named(self):
        self.put_key()
        code, out, _, _ = self.run_psi(answering(LAB_ONLY))
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines()[-1], "полевые данные: нет, только лабораторные")

    def test_a_key_echoed_by_the_api_is_cut_from_the_saved_response(self):
        self.put_key()
        echo = {**FIELD, "analysisUTCTimestamp": "2026-10-13T10:00:00Z", "echo": f"key={KEY}&x={KEY}"}
        code, out, err, _ = self.run_psi(answering(echo))
        self.assertEqual(code, 0, err)
        saved = (self.root / SAVED).read_text(encoding="utf-8")
        self.assertNoKey(out, err, saved)
        self.assertEqual(json.loads(saved)["echo"], "key=&x=")

    def test_a_rerun_on_the_same_day_overwrites_the_response(self):
        self.put_key()
        self.run_psi(answering(FIELD))
        code, _, _, _ = self.run_psi(answering(LAB_ONLY))
        self.assertEqual(code, 0)
        self.assertEqual(self.written(), [SAVED])
        self.assertEqual(json.loads((self.root / SAVED).read_text(encoding="utf-8")), LAB_ONLY)

    def test_no_usable_key_stops_with_code_4_and_writes_nothing(self):
        cases = {"no file": None, "empty file": " \n", "two lines": f"{KEY}\n{KEY}\n"}
        for name, text in cases.items():
            with self.subTest(case=name):
                if text is not None:
                    self.put_key(text)
                elif self.key_file.exists():
                    self.key_file.unlink()
                code, out, err, opened = self.run_psi()
                self.assertEqual(code, 4, err)
                self.assertIn(ASK, err.splitlines())
                self.assertFalse(opened.called)
                self.assertEqual(self.written(), [])
                self.assertNoKey(out, err)

    def test_a_quota_refusal_stops_with_code_3_and_the_api_text(self):
        self.put_key()
        quota = {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED",
                           "message": "Quota exceeded for quota metric 'Queries' and limit 'Queries per day'"}}
        code, out, err, _ = self.run_psi(failing(429, quota))
        self.assertEqual(code, 3)
        self.assertIn("Quota exceeded for quota metric 'Queries'", err)
        self.assertNotIn("нужно от автора", err)
        self.assertEqual(self.written(), [])
        self.assertNoKey(out, err)

    def test_an_error_text_echoing_the_key_is_printed_without_it(self):
        self.put_key()
        code, out, err, _ = self.run_psi(failing(400, {"error": {"code": 400, "message": f"API key not valid: {KEY}"}}))
        self.assertEqual(code, 3)
        self.assertIn("API key not valid", err)
        self.assertNoKey(out, err)
        self.assertNotIn("googleapis.com", err, "error messages carry no request URL")
        self.assertEqual(self.written(), [])

    def test_no_answer_in_time_stops_with_code_3(self):
        self.put_key()
        for error in (socket.timeout("timed out"), urllib.error.URLError(socket.timeout("timed out"))):
            with self.subTest(error=type(error).__name__):
                code, out, err, _ = self.run_psi(mock.Mock(side_effect=error))
                self.assertEqual(code, 3)
                self.assertTrue(err.startswith("остановка:"), err)
                self.assertEqual(self.written(), [])
                self.assertNoKey(out, err)

    def test_a_200_without_lighthouse_stops_with_code_3(self):
        self.put_key()
        for payload in ({"loadingExperience": {"metrics": {}}}, b"<html>not json</html>", [1, 2]):
            with self.subTest(payload=repr(payload)[:30]):
                code, out, err, _ = self.run_psi(answering(payload))
                self.assertEqual(code, 3, err)
                self.assertEqual(self.written(), [])
                self.assertNoKey(out, err)

    def test_bad_arguments_stop_with_code_2_before_any_request(self):
        self.put_key()
        cases = {"page": {"page": "Home"}, "lang": {"lang": "ukr"}, "strategy": {"strategy": "tablet"},
                 "url": {"url": "http://www.example.com/"}}
        for name, args in cases.items():
            with self.subTest(arg=name):
                code, _, _, opened = self.run_psi(**args)
                self.assertEqual(code, 2)
                self.assertFalse(opened.called)
                self.assertEqual(self.written(), [])


if __name__ == "__main__":
    unittest.main()
