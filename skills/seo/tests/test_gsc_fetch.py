"""Tests for gsc_fetch.py against a local HTTP server — run: python3 -m unittest discover -s ~/.claude/skills/seo/tests -v"""
import base64
import hashlib
import http.server
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "gsc_fetch.py"
sys.path.insert(0, str(HERE.parent / "scripts"))
import gsc_file  # noqa: E402

TODAY = "2026-10-11"
SITE = "sc-domain:example.com"
QUERY_PATH = "/api/sites/" + urllib.parse.quote(SITE, safe="") + "/searchAnalytics/query"
CREDS = {"client_id": "cid", "client_secret": "csecret-VALUE", "refresh_token": "rt-SECRET-VALUE"}


class Server:
    """Routes: (method, path) → callable(body: dict) → (status, json)."""

    def __init__(self, routes):
        self.routes = routes
        self.requests = []
        server = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def handle_one(self, method):
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length).decode("utf-8") if length else ""
                if self.headers.get("Content-Type", "").startswith("application/json"):
                    body = json.loads(raw)
                else:
                    body = {k: v[0] for k, v in urllib.parse.parse_qs(raw).items()}
                path = urllib.parse.urlsplit(self.path).path
                server.requests.append((method, path, body, self.headers.get("Authorization")))
                route = server.routes.get((method, path))
                status, payload = route(body) if route else (404, {"error": {"code": 404}})
                data = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                self.handle_one("GET")

            def do_POST(self):
                self.handle_one("POST")

            def log_message(self, *args):
                pass

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def token_ok(body):
    return 200, {"access_token": "at-1", "expires_in": 3600}


def rows(n, start=0):
    return [{"keys": [f"запит {start + i}", "https://example.com/"], "clicks": 1, "impressions": 10.0, "ctr": 0.1,
             "position": 3.456} for i in range(n)]


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()
        self.root = self.tmp / "proj"
        self.root.mkdir()
        self.creds = self.tmp / "home" / ".gsc-oauth.json"
        self.server = None

    def tearDown(self):
        if self.server:
            self.server.close()
        self._tmp.cleanup()

    def serve(self, routes):
        self.server = Server(routes)
        return self.server

    def env(self):
        base = self.server.url if self.server else "http://127.0.0.1:9"
        return dict(os.environ, CLAUDE_GSC_OAUTH_FILE=str(self.creds), SEO_GSC_AUTH_URL=base + "/auth",
                    SEO_GSC_TOKEN_URL=base + "/token", SEO_GSC_API_URL=base + "/api")

    def put_creds(self):
        self.creds.parent.mkdir(parents=True, exist_ok=True)
        self.creds.write_text(json.dumps(CREDS), encoding="utf-8")

    def run_gsc(self, *args):
        cmd = [sys.executable, str(SCRIPT), *args]
        return subprocess.run(cmd, cwd=self.root, env=self.env(), capture_output=True, text=True, timeout=60)

    def fetch(self):
        return self.run_gsc("fetch", "--site", SITE, "--root", str(self.root), "--today", TODAY)

    def snapshot_files(self):
        d = self.root / gsc_file.SNAPSHOT_DIR
        return sorted(p.name for p in d.iterdir()) if d.is_dir() else []

    def assertNoSecrets(self, *texts):
        for t in texts:
            for secret in (CREDS["refresh_token"], CREDS["client_secret"], "at-1"):
                self.assertNotIn(secret, t)


class FetchTest(Base):
    def test_pages_until_a_short_one_and_writes_once(self):
        self.put_creds()
        pages = {0: rows(25000), 25000: rows(2, 25000)}
        self.serve({("POST", "/token"): token_ok,
                    ("POST", QUERY_PATH): lambda b: (200, {"rows": pages[b["startRow"]]})})
        r = self.fetch()
        self.assertEqual(r.returncode, 0, r.stderr)
        rel = "docs/_local/seo/gsc/2026-10-11-example-com.csv"
        self.assertEqual(r.stdout, f"снимок: {rel}\nстрок: 25002\nпериод: 2026-07-11 — 2026-10-08\n")
        bodies = [b for m, p, b, _ in self.server.requests if p == QUERY_PATH]
        self.assertEqual([b["startRow"] for b in bodies], [0, 25000])
        self.assertEqual({(b["startDate"], b["endDate"], tuple(b["dimensions"]), b["rowLimit"]) for b in bodies},
                         {("2026-07-11", "2026-10-08", ("query", "page"), 25000)})
        token_form = self.server.requests[0][2]
        self.assertEqual((token_form["grant_type"], token_form["refresh_token"]), ("refresh_token", CREDS["refresh_token"]))
        self.assertTrue(all(a == "Bearer at-1" for m, p, b, a in self.server.requests if p == QUERY_PATH))
        snap = gsc_file.read(self.root / rel)
        self.assertEqual((snap.findings, len(snap.rows)), ([], 25002))
        self.assertEqual((snap.rows[0]["impressions"], snap.rows[0]["position"]), ("10", "3.46"))
        self.assertNoSecrets(r.stdout, r.stderr, (self.root / rel).read_text(encoding="utf-8"))

    def test_stops_write_nothing(self):
        def quota(b):
            return 403, {"error": {"code": 403, "errors": [{"reason": "quotaExceeded"}], "status": "PERMISSION_DENIED"}}

        cases = [
            ({("POST", "/token"): lambda b: (400, {"error": "invalid_grant"})}, "токен Search Console истёк или отозван", "gsc_fetch.py auth"),
            ({("POST", "/token"): token_ok, ("POST", QUERY_PATH): lambda b: (429, {})}, "квота", "повторить позже"),
            ({("POST", "/token"): token_ok, ("POST", QUERY_PATH): quota}, "квота", "повторить позже"),
            ({("POST", "/token"): token_ok, ("POST", QUERY_PATH): lambda b: (403, {"error": {"errors": [{"reason": "forbidden"}]}})},
             f"нет доступа к ресурсу {SITE}", "добавить аккаунт"),
            ({("POST", "/token"): token_ok}, f"ресурса {SITE} нет у аккаунта", "gsc_fetch.py sites"),
            ({("POST", "/token"): token_ok, ("POST", QUERY_PATH): lambda b: (500, {})}, "нет ответа", "повторить"),
        ]
        self.put_creds()
        for routes, what, ask in cases:
            self.serve(routes)
            r = self.fetch()
            self.server.close()
            self.server = None
            self.assertEqual(r.returncode, 3, (what, r.stderr))
            self.assertIn(f"остановка: {what}", r.stderr)
            self.assertIn("нужно от автора:", r.stderr)
            self.assertIn(ask, r.stderr)
            self.assertNoSecrets(r.stdout, r.stderr)
            self.assertEqual(self.snapshot_files(), [], what)

    def test_error_on_the_second_page_writes_nothing(self):
        self.put_creds()
        self.serve({("POST", "/token"): token_ok,
                    ("POST", QUERY_PATH): lambda b: (200, {"rows": rows(25000)}) if b["startRow"] == 0 else (429, {})})
        self.assertEqual(self.fetch().returncode, 3)
        self.assertEqual(self.snapshot_files(), [])

    def test_no_authorization(self):
        r = self.fetch()
        self.assertEqual(r.returncode, 4)
        self.assertIn("нет авторизации Search Console", r.stderr)


class SitesTest(Base):
    def test_lists_properties(self):
        self.put_creds()
        self.serve({("POST", "/token"): token_ok, ("GET", "/api/sites"): lambda b: (200, {"siteEntry": [
            {"siteUrl": "sc-domain:example.com", "permissionLevel": "siteOwner"},
            {"siteUrl": "https://a.example/", "permissionLevel": "siteRestrictedUser"}]})})
        r = self.run_gsc("sites")
        self.assertEqual((r.returncode, r.stdout), (0, "https://a.example/  siteRestrictedUser\nsc-domain:example.com  siteOwner\n"))


class AuthTest(Base):
    def client_file(self):
        p = self.tmp / "client.json"
        p.write_text(json.dumps({"installed": {"client_id": "cid", "client_secret": "csecret-VALUE"}}), encoding="utf-8")
        return p

    def start_auth(self):
        cmd = [sys.executable, str(SCRIPT), "auth", "--client-file", str(self.client_file()), "--timeout", "20"]
        proc = subprocess.Popen(cmd, cwd=self.root, env=self.env(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        line = proc.stdout.readline()
        self.assertTrue(line.startswith("открой в браузере: "), line)
        consent = urllib.parse.urlsplit(line.split(": ", 1)[1].strip())
        return proc, {k: v[0] for k, v in urllib.parse.parse_qs(consent.query).items()}

    def redirect(self, q, **params):
        urllib.request.urlopen(q["redirect_uri"] + "/?" + urllib.parse.urlencode(params), timeout=10).read()

    def test_consent_code_becomes_a_private_refresh_token(self):
        self.serve({("POST", "/token"): lambda b: (200, {"access_token": "at-1", "refresh_token": "rt-SECRET-VALUE",
                                                        "scope": "https://www.googleapis.com/auth/webmasters.readonly"})})
        proc, q = self.start_auth()
        self.assertEqual((q["scope"], q["access_type"], q["code_challenge_method"]),
                         ("https://www.googleapis.com/auth/webmasters.readonly", "offline", "S256"))
        self.assertTrue(q["redirect_uri"].startswith("http://127.0.0.1:"))
        self.redirect(q, code="the-code", state=q["state"])
        out, err = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 0, err)
        self.assertEqual(out, f"авторизация сохранена: {self.creds}\n")
        form = self.server.requests[-1][2]
        verifier_hash = base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest()).rstrip(b"=").decode()
        self.assertEqual((form["grant_type"], form["code"], verifier_hash, form["redirect_uri"]),
                         ("authorization_code", "the-code", q["code_challenge"], q["redirect_uri"]))
        self.assertEqual(stat.S_IMODE(self.creds.stat().st_mode), 0o600)
        self.assertEqual(json.loads(self.creds.read_text())["refresh_token"], "rt-SECRET-VALUE")
        self.assertNoSecrets(out, err)

    def test_foreign_state_or_refusal_stops(self):
        self.serve({("POST", "/token"): lambda b: (200, {"refresh_token": "x"})})
        for params in ({"code": "c", "state": "other"}, {"error": "access_denied"}):
            proc, q = self.start_auth()
            self.redirect(q, **params)
            out, err = proc.communicate(timeout=30)
            self.assertEqual(proc.returncode, 3, err)
            self.assertFalse(self.creds.exists())

    def test_refuses_a_path_under_project_docs(self):
        self.creds = self.root / "docs" / "seo" / "oauth.json"
        r = self.run_gsc("auth", "--client-file", str(self.client_file()))
        self.assertEqual(r.returncode, 2)
        self.assertIn("не пишется под docs/", r.stderr)
        self.assertFalse(self.creds.exists())


if __name__ == "__main__":
    unittest.main()
