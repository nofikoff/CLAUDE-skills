"""duetctl.py: install, uninstall, rotate-token, status (tasks.md T011, FR-016).

Each case runs duetctl.py as the author would, in its own process, with HOME, DUET_MAILBOX_HOME, launchctl
(DUETCTL_LAUNCHCTL) and pbcopy (DUETCTL_PBCOPY) replaced: nothing reaches the real launchd, clipboard or
state directory. Python 3.9 syntax: duetctl.py runs on the system interpreter.
"""
import dataclasses
import http.server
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


if __name__ == "__main__":
    unittest.main()
