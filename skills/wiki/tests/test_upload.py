"""The wiki address comes from BOOKSTACK_URL at the first request, never from a default (skills/wiki/README.md).

Run: python3 -m unittest discover -s ~/.claude/skills/wiki/tests
"""
import importlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SKILL = Path(__file__).resolve().parents[1]
SYSTEM_PYTHON = "/usr/bin/python3"
URL = "https://wiki.example.org"
READY = importlib.util.find_spec("markdown") is not None


def load_upload():
    if str(SKILL) not in sys.path:
        sys.path.insert(0, str(SKILL))
    return importlib.import_module("upload")


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class SystemPythonTest(unittest.TestCase):
    """ADR-012: skill scripts import on the system Python 3.9, whichever interpreter runs the suite. `markdown` is
    stubbed, so the import itself is what is tested."""

    @unittest.skipUnless(os.path.exists(SYSTEM_PYTHON), "no system python")
    def test_module_imports_on_the_system_python(self):
        code = "import sys, types; sys.modules['markdown'] = types.ModuleType('markdown'); " \
               "sys.path.insert(0, sys.argv[1]); import upload"
        p = subprocess.run([SYSTEM_PYTHON, "-c", code, str(SKILL)], capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)


@unittest.skipUnless(READY, "upload.py needs the markdown package")
class BaseUrlTest(unittest.TestCase):
    def setUp(self):
        self.upload = load_upload()
        self.upload._base_urls.clear()
        self.addCleanup(self.upload._base_urls.clear)
        self.tmp = Path(tempfile.mkdtemp(prefix="wiki-upload-"))
        self.without = self.tmp / "without.env"
        self.without.write_text("BOOKSTACK_TOKEN_ID=x\n", encoding="utf-8")
        self.with_key = self.tmp / "with.env"
        self.with_key.write_text(f"BOOKSTACK_URL={URL}/\n", encoding="utf-8")
        environ = mock.patch.dict(os.environ)
        environ.start()
        self.addCleanup(environ.stop)
        os.environ.pop("BOOKSTACK_URL", None)

    def test_import_does_not_read_the_key(self):
        import claude_env
        asked = []
        real_get = claude_env.get
        sys.modules.pop("upload", None)
        with mock.patch.object(claude_env, "get", side_effect=lambda key, *a: asked.append(key) or real_get(key, *a)):
            load_upload()
        self.assertNotIn("BOOKSTACK_URL", asked)

    def test_help_runs_without_the_key(self):
        env = {k: v for k, v in os.environ.items() if k != "BOOKSTACK_URL"}
        p = subprocess.run([sys.executable, str(SKILL / "upload.py"), "--help"], env=env,
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_first_request_without_the_key_refuses_naming_it(self):
        api = self.upload.BookStackApi("id:secret", str(self.without))
        with mock.patch.object(self.upload.urllib.request, "urlopen") as urlopen:
            with self.assertRaises(SystemExit) as refused:
                api.request("GET", "/books")
        self.assertIn("BOOKSTACK_URL", str(refused.exception.code))
        urlopen.assert_not_called()

    # The token travels with every request: an address that is not https, or has no scheme to tell, is refused
    # before anything is sent, with the name of the key.
    def test_address_that_is_not_https_is_refused_naming_the_key(self):
        for value in ("http://wiki.example.org", "wiki.example.org", "//wiki.example.org", "ftp://wiki.example.org",
                      "https://", "http://localhost.example.org", "http://localhost@wiki.example.org"):
            with self.subTest(value=value):
                os.environ["BOOKSTACK_URL"] = value
                self.upload._base_urls.clear()
                api = self.upload.BookStackApi("id:secret", str(self.without))
                with mock.patch.object(self.upload.urllib.request, "urlopen") as urlopen:
                    with self.assertRaises(SystemExit) as refused:
                        api.request("GET", "/books")
                self.assertIn("BOOKSTACK_URL", str(refused.exception.code))
                urlopen.assert_not_called()

    def test_https_of_any_host_and_http_of_localhost_are_accepted(self):
        for value in ("http://localhost:6875", "http://127.0.0.1:6875/", "HTTPS://Wiki.Example.org/"):
            with self.subTest(value=value):
                os.environ["BOOKSTACK_URL"] = value
                self.upload._base_urls.clear()
                self.assertEqual(self.upload.base_url(str(self.without)), value.rstrip("/"))

    def test_request_goes_to_the_key(self):
        api = self.upload.BookStackApi("id:secret", str(self.with_key))
        with mock.patch.object(self.upload.urllib.request, "urlopen",
                               return_value=FakeResponse(json.dumps({"data": []}).encode())) as urlopen:
            self.assertEqual(api.request("GET", "/books"), {"data": []})
        self.assertEqual(urlopen.call_args[0][0].full_url, f"{URL}/api/books")

    def test_environment_wins_over_the_file(self):
        os.environ["BOOKSTACK_URL"] = "https://other.example.net"
        self.assertEqual(self.upload.base_url(str(self.with_key)), "https://other.example.net")

    # The documented order (skills/wiki/README.md): the address is not bound to the token's source.
    def test_environment_address_applies_to_a_token_read_from_the_file(self):
        both = self.tmp / "both.env"
        both.write_text(f"BOOKSTACK_URL={URL}\nBOOKSTACK_TOKEN_ID=i\nBOOKSTACK_TOKEN_SECRET=s\n", encoding="utf-8")
        os.environ["BOOKSTACK_URL"] = "https://other.example.net"
        args = mock.Mock(token_id=None, token_secret=None, env_file=str(both))
        api = self.upload.BookStackApi(self.upload.resolve_token(args), str(both))
        with mock.patch.object(self.upload.urllib.request, "urlopen",
                               return_value=FakeResponse(json.dumps({"data": []}).encode())) as urlopen:
            api.request("GET", "/books")
        self.assertEqual(urlopen.call_args[0][0].full_url, "https://other.example.net/api/books")
        self.assertEqual(urlopen.call_args[0][0].get_header("Authorization"), "Token i:s")

    def test_content_url_uses_the_key(self):
        api = self.upload.BookStackApi("id:secret", str(self.with_key))
        api._book_slugs[7] = "handbook"
        self.assertEqual(api.content_url("page", {"book_id": 7, "slug": "intro"}),
                         f"{URL}/books/handbook/page/intro")


if __name__ == "__main__":
    unittest.main()
