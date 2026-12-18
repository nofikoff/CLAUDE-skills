"""duetctl.py: install, uninstall, rotate-token, status (tasks.md T011, FR-016).

Each case runs duetctl.py as the author would, in its own process, with HOME, DUET_MAILBOX_HOME, launchctl
(DUETCTL_LAUNCHCTL) and pbcopy (DUETCTL_PBCOPY) replaced: nothing reaches the real launchd, clipboard or
state directory. Python 3.9 syntax: duetctl.py runs on the system interpreter.
"""
import contextlib
import dataclasses
import http.server
import io
import json
import os
import plistlib
import shutil
import socketserver
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from duet_mailbox import config  # noqa: E402

DUETCTL = ROOT / "duetctl.py"
MAILBOX_LABEL = "local.claude.duet-mailbox"
TUNNEL_LABEL = "local.claude.duet-tunnel"
UID = os.getuid()

FAKE_LAUNCHCTL = """#!/bin/sh
echo "$*" >> "$FAKE_LAUNCHCTL_LOG"
if [ "$1" = bootstrap ] && [ -n "$FAKE_BOOTSTRAP_FAIL" ]; then
  echo "Bootstrap failed: 5: Input/output error" >&2
  exit 5
fi
if [ "$1" = bootout ] && [ -n "$FAKE_NOT_LOADED" ]; then
  echo "Boot-out failed: 3: No such process" >&2
  exit 3
fi
exit 0
"""

FAKE_PBCOPY = """#!/bin/sh
[ -n "$FAKE_PBCOPY_FAIL" ] && exit 1
cat > "$FAKE_CLIPBOARD"
"""


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def executable(path: Path, body: str) -> Path:
    path.write_text(body, encoding="utf-8")
    os.chmod(str(path), 0o755)
    return path


class DuetctlCase(unittest.TestCase):
    def setUp(self):
        # Short: the socket of the status case lives here, and a unix socket path is limited to 104 bytes.
        self.tmp = Path(tempfile.mkdtemp(prefix="duet-", dir="/tmp"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.state = self.tmp / "s"
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        for name in ("uv", "gitleaks", "cloudflared"):
            executable(self.bin / name, "#!/bin/sh\nexit 0\n")
        self.launchctl_log = self.tmp / "launchctl.log"
        self.clipboard = self.tmp / "clipboard"
        self.extra_env = {}

    @property
    def agents(self) -> Path:
        return self.home / "Library" / "LaunchAgents"

    def env(self) -> dict:
        env = {
            "HOME": str(self.home),
            "PATH": "{}:/usr/bin:/bin".format(self.bin),
            "DUET_MAILBOX_HOME": str(self.state),
            "DUETCTL_LAUNCHCTL": str(executable(self.tmp / "launchctl", FAKE_LAUNCHCTL)),
            "DUETCTL_PBCOPY": str(executable(self.tmp / "pbcopy", FAKE_PBCOPY)),
            "FAKE_LAUNCHCTL_LOG": str(self.launchctl_log),
            "FAKE_CLIPBOARD": str(self.clipboard),
        }
        env.update(self.extra_env)
        return env

    def run_ctl(self, *args, expect=0):
        proc = subprocess.run([sys.executable, str(DUETCTL)] + list(args), stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, env=self.env(), timeout=60)
        out, err = proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8")
        if expect is not None:
            self.assertEqual(proc.returncode, expect, out + err)
        return proc.returncode, out, err

    def launchctl_calls(self):
        if not self.launchctl_log.exists():
            return []
        return self.launchctl_log.read_text(encoding="utf-8").splitlines()

    def settings(self) -> config.Config:
        return config.load(self.state / "config.json")


class InstallTest(DuetctlCase):
    def test_first_install_creates_state_token_and_agent(self):
        _, out, err = self.run_ctl("install", "--no-tunnel")
        self.assertEqual(mode(self.state), 0o700)
        self.assertEqual(mode(self.state / "config.json"), 0o600)
        settings = self.settings()
        self.assertGreaterEqual(len(settings.token), 43)  # token_urlsafe(32): 256 bits
        self.assertNotIn(settings.token, out + err)
        self.assertIsNone(settings.host)
        self.assertEqual(settings.port, 8932)
        self.assertEqual((settings.uv, settings.gitleaks, settings.cloudflared),
                         tuple(str(self.bin / name) for name in ("uv", "gitleaks", "cloudflared")))

    def test_agent_plist_runs_the_server_under_uv_with_logs_in_the_state_dir(self):
        self.run_ctl("install", "--no-tunnel")
        plist_path = self.agents / (MAILBOX_LABEL + ".plist")
        with open(str(plist_path), "rb") as handle:
            plist = plistlib.load(handle)
        self.assertEqual(plist["Label"], MAILBOX_LABEL)
        self.assertEqual(plist["ProgramArguments"], [str(self.bin / "uv"), "run", "--script", str(ROOT / "server.py")])
        self.assertIs(plist["KeepAlive"], True)
        self.assertIs(plist["RunAtLoad"], True)
        self.assertEqual(plist["EnvironmentVariables"]["DUET_MAILBOX_HOME"], str(self.state))
        for key in ("StandardOutPath", "StandardErrorPath"):
            self.assertEqual(Path(plist[key]).parent, self.state / "logs", key)
        self.assertEqual(mode(plist_path) & 0o022, 0)  # launchd refuses a plist others can write

    def test_install_boots_the_agent_out_and_in(self):
        self.run_ctl("install", "--no-tunnel")
        plist = self.agents / (MAILBOX_LABEL + ".plist")
        self.assertEqual(self.launchctl_calls(), [
            "bootout gui/{}/{}".format(UID, MAILBOX_LABEL),
            "bootstrap gui/{} {}".format(UID, plist),
        ])

    def test_a_second_install_keeps_the_token_and_reloads_the_agent(self):
        self.run_ctl("install", "--no-tunnel")
        token = self.settings().token
        self.run_ctl("install", "--no-tunnel")
        self.assertEqual(self.settings().token, token)
        self.assertEqual([call.split()[0] for call in self.launchctl_calls()],
                         ["bootout", "bootstrap", "bootout", "bootstrap"])

    def test_an_agent_that_is_not_loaded_yet_is_not_an_error(self):
        self.extra_env["FAKE_NOT_LOADED"] = "1"
        self.run_ctl("install", "--no-tunnel")

    def test_host_is_recorded_and_kept_by_a_later_install(self):
        self.run_ctl("install", "--no-tunnel", "--host", "duet-mailbox.example.com")
        self.assertEqual(self.settings().host, "duet-mailbox.example.com")
        self.run_ctl("install", "--no-tunnel")
        self.assertEqual(self.settings().host, "duet-mailbox.example.com")

    def test_a_failing_bootstrap_is_reported(self):
        self.extra_env["FAKE_BOOTSTRAP_FAIL"] = "1"
        code, out, err = self.run_ctl("install", "--no-tunnel", expect=None)
        self.assertNotEqual(code, 0)
        self.assertIn("Input/output error", out + err)

    def test_a_config_wider_than_0600_is_refused_and_left_as_it_is(self):
        self.run_ctl("install", "--no-tunnel")
        path = self.state / "config.json"
        os.chmod(str(path), 0o644)
        before = path.read_bytes()
        code, out, err = self.run_ctl("install", "--no-tunnel", expect=None)
        self.assertNotEqual(code, 0)
        self.assertIn("0644", out + err)
        self.assertEqual(path.read_bytes(), before)

    def test_without_uv_nothing_is_installed(self):
        if shutil.which("uv", path="/opt/homebrew/bin:/usr/local/bin"):
            self.skipTest("a uv outside the fake PATH is found by the fallback search")
        (self.bin / "uv").unlink()
        code, out, err = self.run_ctl("install", "--no-tunnel", expect=None)
        self.assertNotEqual(code, 0)
        self.assertIn("uv", out + err)
        self.assertFalse((self.agents / (MAILBOX_LABEL + ".plist")).exists())


class UninstallTest(DuetctlCase):
    def test_both_agents_go_and_the_state_stays(self):
        self.run_ctl("install", "--no-tunnel")
        tunnel_plist = self.agents / (TUNNEL_LABEL + ".plist")
        tunnel_plist.write_bytes(b"x")
        self.launchctl_log.unlink()
        self.run_ctl("uninstall")
        self.assertEqual(sorted(self.launchctl_calls()), sorted([
            "bootout gui/{}/{}".format(UID, MAILBOX_LABEL),
            "bootout gui/{}/{}".format(UID, TUNNEL_LABEL),
        ]))
        self.assertEqual(list(self.agents.iterdir()), [])
        self.assertTrue((self.state / "config.json").exists())

    def test_purge_removes_the_state_dir(self):
        self.run_ctl("install", "--no-tunnel")
        self.run_ctl("uninstall", "--purge")
        self.assertFalse(self.state.exists())

    def test_uninstall_of_nothing_succeeds(self):
        self.extra_env["FAKE_NOT_LOADED"] = "1"
        self.run_ctl("uninstall")


HOST = "duet-mailbox.example.com"
TUNNEL_ID = "6f1c2b9e-1d2c-4f3a-9b8e-0a1b2c3d4e5f"
REAL_CLOUDFLARED = shutil.which("cloudflared", path="/opt/homebrew/bin:/usr/local/bin")


class TunnelCase(DuetctlCase):
    def setUp(self):
        super().setUp()
        cloudflared_dir = self.home / ".cloudflared"
        cloudflared_dir.mkdir()
        self.credentials = cloudflared_dir / (TUNNEL_ID + ".json")
        self.credentials.write_text(json.dumps({"AccountTag": "account", "TunnelID": TUNNEL_ID}), encoding="utf-8")
        os.chmod(str(self.credentials), 0o400)
        self.yml = self.state / "cloudflared.yml"

    def install(self, *extra, expect=0):
        return self.run_ctl("install", "--host", HOST, "--credentials", str(self.credentials), *extra,
                            expect=expect)


class TunnelInstallTest(TunnelCase):
    """install with a tunnel (tasks.md T022, FR-015): cloudflared.yml, the tunnel agent, its launchd calls."""

    def test_ingress_sends_only_duet_to_the_mailbox_and_404_to_the_rest(self):
        self.install()
        self.assertEqual(mode(self.yml), 0o600)
        text = self.yml.read_text(encoding="utf-8")
        self.assertIn(TUNNEL_ID, text)
        self.assertIn(str(self.credentials), text)
        if REAL_CLOUDFLARED is None:
            self.skipTest("cloudflared is not installed: the rules are not checked by cloudflared itself")
        env = {"HOME": str(self.home), "PATH": "/usr/bin:/bin"}
        cases = {f"https://{HOST}/duet": 0, f"https://{HOST}/duet/x": 0, f"https://{HOST}/duetx": 1,
                 f"https://{HOST}/other": 1, f"https://{HOST}/": 1, "https://evil.example/duet": 1}
        for url, rule in cases.items():
            proc = subprocess.run([REAL_CLOUDFLARED, "tunnel", "--config", str(self.yml), "ingress", "rule", url],
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, timeout=30)
            out = proc.stdout.decode("utf-8", "replace")
            self.assertIn(f"Matched rule #{rule}", out, url)
            if rule == 0:
                self.assertIn("service: http://127.0.0.1:8932", out)
            else:
                self.assertIn("http_status:404", out)

    def test_tunnel_agent_runs_cloudflared_with_the_config(self):
        self.install()
        with open(str(self.agents / (TUNNEL_LABEL + ".plist")), "rb") as handle:
            plist = plistlib.load(handle)
        self.assertEqual(plist["Label"], TUNNEL_LABEL)
        self.assertEqual(plist["ProgramArguments"],
                         [str(self.bin / "cloudflared"), "tunnel", "--config", str(self.yml), "run"])
        self.assertIs(plist["KeepAlive"], True)
        for key in ("StandardOutPath", "StandardErrorPath"):
            self.assertEqual(Path(plist[key]).parent, self.state / "logs", key)

    def test_both_agents_are_loaded_and_the_tunnel_is_recorded(self):
        self.install("--tunnel", "duet-mailbox")
        self.assertEqual(self.launchctl_calls(), [
            "bootout gui/{}/{}".format(UID, MAILBOX_LABEL),
            "bootstrap gui/{} {}".format(UID, self.agents / (MAILBOX_LABEL + ".plist")),
            "bootout gui/{}/{}".format(UID, TUNNEL_LABEL),
            "bootstrap gui/{} {}".format(UID, self.agents / (TUNNEL_LABEL + ".plist")),
        ])
        settings = self.settings()
        self.assertEqual((settings.host, settings.tunnel_name, settings.credentials_file),
                         (HOST, "duet-mailbox", str(self.credentials)))

    def test_a_later_install_keeps_the_tunnel_from_the_config(self):
        self.install()
        before = self.yml.read_bytes()
        self.launchctl_log.unlink()
        self.run_ctl("install")
        self.assertEqual(self.yml.read_bytes(), before)
        self.assertIn("bootstrap gui/{} {}".format(UID, self.agents / (TUNNEL_LABEL + ".plist")),
                      self.launchctl_calls())

    def test_no_tunnel_leaves_the_tunnel_alone(self):
        self.run_ctl("install", "--no-tunnel")
        self.assertFalse(self.yml.exists())
        self.assertFalse((self.agents / (TUNNEL_LABEL + ".plist")).exists())

    def test_a_tunnel_needs_a_host(self):
        code, out, err = self.run_ctl("install", "--credentials", str(self.credentials), expect=None)
        self.assertNotEqual(code, 0)
        self.assertIn("--host", out + err)
        self.assertFalse(self.state.exists())

    def test_a_tunnel_needs_its_credentials(self):
        code, out, err = self.run_ctl("install", "--host", HOST, expect=None)
        self.assertNotEqual(code, 0)
        self.assertIn("--credentials", out + err)
        self.assertFalse((self.agents / (MAILBOX_LABEL + ".plist")).exists())

    def test_credentials_without_a_tunnel_id_are_refused(self):
        os.chmod(str(self.credentials), 0o600)
        self.credentials.write_text("{}", encoding="utf-8")
        code, out, err = self.install(expect=None)
        self.assertNotEqual(code, 0)
        self.assertIn("TunnelID", out + err)
        self.assertFalse(self.yml.exists())


class TunnelOffTest(TunnelCase):
    def test_only_the_tunnel_agent_stops_and_the_journal_stays(self):
        self.install()
        journal = self.state / "mailbox.db"
        journal.write_bytes(b"journal")
        config_before = (self.state / "config.json").read_bytes()
        self.launchctl_log.unlink()
        _, out, _ = self.run_ctl("tunnel-off")
        self.assertEqual(self.launchctl_calls(), ["bootout gui/{}/{}".format(UID, TUNNEL_LABEL)])
        # Without its plist the agent does not come back at the next login.
        self.assertFalse((self.agents / (TUNNEL_LABEL + ".plist")).exists())
        self.assertTrue((self.agents / (MAILBOX_LABEL + ".plist")).exists())
        self.assertEqual(journal.read_bytes(), b"journal")
        self.assertEqual((self.state / "config.json").read_bytes(), config_before)
        self.assertIn(TUNNEL_LABEL, out)

    def test_tunnel_off_without_a_tunnel_succeeds(self):
        self.extra_env["FAKE_NOT_LOADED"] = "1"
        self.run_ctl("tunnel-off")


class FakeEdge:
    """The public host as the Mac reaches it: one canned answer to GET /duet."""

    def __init__(self, code, headers):
        class Handler(http.server.BaseHTTPRequestHandler):
            def version_string(self):
                return headers.get("Server", "BaseHTTP")

            def do_GET(self):
                self.send_response(code)
                for key, value in headers.items():
                    if key != "Server":
                        self.send_header(key, value)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:{}/duet".format(self.server.server_address[1])
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


class WafTest(unittest.TestCase):
    """status checks the WAF rule from the Mac (FR-028): only a 403 from Cloudflare itself counts."""

    def setUp(self):
        import duetctl
        self.duetctl = duetctl

    def verdict(self, code, headers):
        edge = FakeEdge(code, headers)
        self.addCleanup(edge.stop)
        return self.duetctl.waf_check(edge.url)

    def test_a_cloudflare_403_is_the_rule_in_place(self):
        self.assertEqual(self.verdict(403, {"Server": "cloudflare", "CF-RAY": "8f00-AMS"}),
                         (True, "WAF: на месте (403)"))

    def test_the_mailbox_answering_means_no_rule(self):
        ok, line = self.verdict(401, {"Server": "cloudflare", "CF-RAY": "8f00-AMS", "WWW-Authenticate": "Bearer"})
        self.assertFalse(ok)
        self.assertEqual(line, "WAF: НЕТ (ответил почтовый ящик, 401)")

    def test_a_403_not_from_cloudflare_is_not_the_rule(self):
        ok, line = self.verdict(403, {"Server": "nginx"})
        self.assertFalse(ok)
        self.assertTrue(line.startswith("WAF: НЕТ (403"), line)

    def test_any_other_answer_is_named(self):
        ok, line = self.verdict(200, {"Server": "cloudflare", "CF-RAY": "8f00-AMS"})
        self.assertFalse(ok)
        self.assertIn("200", line)

    def test_no_answer_is_not_a_verdict(self):
        edge = FakeEdge(403, {})
        url = edge.url
        edge.stop()
        ok, line = self.duetctl.waf_check(url)
        self.assertFalse(ok)
        self.assertTrue(line.startswith("WAF: НЕ проверен"), line)


class RotateTokenTest(DuetctlCase):
    def setUp(self):
        super().setUp()
        self.run_ctl("install", "--no-tunnel")
        self.old = self.settings().token

    def test_new_token_goes_to_the_clipboard_and_never_to_the_output(self):
        _, out, err = self.run_ctl("rotate-token")
        new = self.settings().token
        self.assertNotEqual(new, self.old)
        self.assertGreaterEqual(len(new), 43)
        self.assertEqual(self.clipboard.read_text(encoding="utf-8"), new)
        self.assertIn("токен в буфере обмена", out)
        self.assertNotIn(new, out + err)
        self.assertNotIn(self.old, out + err)
        self.assertEqual(mode(self.state / "config.json"), 0o600)

    def test_print_flag_prints_the_token_and_leaves_the_clipboard(self):
        _, out, _ = self.run_ctl("rotate-token", "--print")
        self.assertEqual(out.strip(), self.settings().token)
        self.assertFalse(self.clipboard.exists())

    def test_a_failing_clipboard_keeps_the_old_token(self):
        self.extra_env["FAKE_PBCOPY_FAIL"] = "1"
        code, out, err = self.run_ctl("rotate-token", expect=None)
        self.assertNotEqual(code, 0)
        self.assertEqual(self.settings().token, self.old)
        self.assertNotIn(self.old, out + err)

    def test_other_fields_survive_the_rotation(self):
        before = self.settings()
        self.run_ctl("rotate-token")
        after = self.settings()
        self.assertEqual((after.port, after.uv, after.gitleaks), (before.port, before.uv, before.gitleaks))


class RotateWithoutInstallTest(DuetctlCase):
    def test_rotate_before_install_fails(self):
        code, out, err = self.run_ctl("rotate-token", expect=None)
        self.assertNotEqual(code, 0)
        self.assertIn("install", out + err)


class FakeSocket:
    def __init__(self, path: Path):
        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                if self.rfile.readline():
                    self.wfile.write(b'{"error": "unknown_op"}\n')

        self.server = socketserver.ThreadingUnixStreamServer(str(path), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


class FakeHttp:
    """The mailbox's /duet as duetctl sees it: one JSON-RPC answer per POST, every request recorded."""

    def __init__(self, result):
        self.requests = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                outer.requests.append((self.path, dict(self.headers), json.loads(body)))
                data = json.dumps({"jsonrpc": "2.0", "id": 1, "result": result}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


STATUS = {"version": "1.0.0", "last_event_at": "2026-12-18T21:00:00.000+00:00",
          "sessions": {"working": 1, "idle": 2, "waiting_permission": 0, "waiting_input": 0, "ended": 0, "lost": 0},
          "spool_bytes": 0, "journal_events": 12, "last_external_call_at": None, "write_error": None}


class StatusTest(DuetctlCase):
    def setUp(self):
        super().setUp()
        self.run_ctl("install", "--no-tunnel")

    def serve(self, result=None):
        sock = FakeSocket(self.state / "hook.sock")
        self.addCleanup(sock.stop)
        web = FakeHttp(result if result is not None else {
            "content": [{"type": "text", "text": json.dumps(STATUS)}], "structuredContent": STATUS,
            "isError": False})
        self.addCleanup(web.stop)
        config.save(dataclasses.replace(self.settings(), port=web.port), self.state / "config.json")
        return web

    def test_everything_in_place(self):
        web = self.serve()
        _, out, err = self.run_ctl("status")
        self.assertIn("сокет: отвечает", out)
        self.assertIn("0700", out)
        self.assertIn("0600", out)
        self.assertIn("journal_events: 12", out)
        self.assertIn("version: 1.0.0", out)
        token = self.settings().token
        self.assertNotIn(token, out + err)
        path, headers, body = web.requests[0]
        self.assertEqual(path, "/duet")
        self.assertEqual(headers["Authorization"], "Bearer " + token)
        self.assertIn("application/json", headers["Accept"])
        self.assertIn("text/event-stream", headers["Accept"])
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertEqual((body["method"], body["params"]["name"]), ("tools/call", "status"))

    def test_a_tool_error_is_reported(self):
        self.serve({"content": [{"type": "text", "text": "сбой"}], "isError": True})
        code, out, _ = self.run_ctl("status", expect=None)
        self.assertNotEqual(code, 0)
        self.assertIn("сбой", out)

    def test_nothing_running(self):
        code, out, _ = self.run_ctl("status", expect=None)
        self.assertNotEqual(code, 0)
        self.assertIn("сокет: НЕ отвечает", out)
        self.assertIn("status: НЕ отвечает", out)

    def test_wide_permissions_are_reported(self):
        self.serve()
        os.chmod(str(self.state), 0o755)
        code, out, _ = self.run_ctl("status", expect=None)
        self.assertNotEqual(code, 0)
        self.assertIn("0755", out)

    def test_a_config_wider_than_0600_is_reported_and_its_token_not_used(self):
        web = self.serve()
        os.chmod(str(self.state / "config.json"), 0o644)
        code, out, _ = self.run_ctl("status", expect=None)
        self.assertNotEqual(code, 0)
        self.assertIn("0644", out)
        self.assertEqual(web.requests, [])

    def test_without_a_tunnel_the_waf_is_not_checked(self):
        self.serve()
        _, out, _ = self.run_ctl("status")
        self.assertIn("WAF: не проверяется", out)

    def test_with_a_tunnel_the_waf_verdict_decides_the_exit(self):
        web = self.serve()
        config.save(dataclasses.replace(self.settings(), host=HOST), self.state / "config.json")
        for code, headers, expected_exit in ((403, {"Server": "cloudflare", "CF-RAY": "1"}, 0),
                                             (401, {"Server": "cloudflare", "CF-RAY": "1"}, 1)):
            edge = FakeEdge(code, headers)
            self.addCleanup(edge.stop)
            # The public URL is the one input a test cannot reach; status itself runs in this process.
            import duetctl
            out = io.StringIO()
            with mock.patch.dict(os.environ, self.env()), mock.patch.object(duetctl, "public_url",
                                                                            return_value=edge.url), \
                    contextlib.redirect_stdout(out):
                self.assertEqual(duetctl.main(["status"]), expected_exit, out.getvalue())
            self.assertIn("WAF: ", out.getvalue())
        self.assertTrue(web.requests)


if __name__ == "__main__":
    unittest.main()
