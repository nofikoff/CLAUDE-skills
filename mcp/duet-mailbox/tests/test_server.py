"""Mailbox assembly: scheduler, lifespan, logging, and one real start under uvicorn."""
import asyncio
import json
import logging
import logging.handlers
import os
import secrets
import shutil
import signal
import socket
import stat
import string
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from starlette.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from duet_mailbox import PROTOCOL_VERSION, config, protocol, redact, sessions, tools  # noqa: E402
from duet_mailbox.store import SCHEMA_VERSION  # noqa: E402

ACCEPT = "application/json, text/event-stream"
GITLEAKS = shutil.which("gitleaks") or "/opt/homebrew/bin/gitleaks"
PROCESS_TOKEN = "token-of-the-process-test"


def short_tmp() -> Path:
    # A unix socket path is limited to 104 bytes on macOS.
    return Path(tempfile.mkdtemp(prefix="duet-", dir="/tmp"))


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def ask_socket(path: Path, request: dict) -> dict:
    conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    conn.settimeout(5)
    try:
        conn.connect(str(path))
        conn.sendall(json.dumps(request).encode("utf-8") + b"\n")
        data = b""
        while not data.endswith(b"\n"):
            chunk = conn.recv(65536)
            if not chunk:
                break
            data += chunk
        return json.loads(data)
    finally:
        conn.close()


def make_mailbox(*args, **kwargs) -> server.Mailbox:
    """A Mailbox that finds no live sessions: the real scan would bring the Claude Code sessions of this Mac in."""
    kwargs.setdefault("scan", list)
    return server.Mailbox(*args, **kwargs)


def rpc(method: str, params: dict = None) -> dict:
    body = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        body["params"] = params
    return body


def observe_request(text: str) -> dict:
    return {"op": "observe", "v": PROTOCOL_VERSION, "uid": uuid.uuid4().hex, "pid": os.getpid(),
            "proc_start": protocol.proc_start(os.getpid()), "session_id": "conv-1", "cwd": "/Users/x/proj",
            "at": protocol.utc_now(), "cc_version": "2.1.352", "event": "UserPromptSubmit",
            "title": None, "text": text, "detail": {}}


class SchedulerTest(unittest.IsolatedAsyncioTestCase):
    async def test_a_job_runs_at_start_and_then_every_interval(self):
        runs = []
        scheduler = server.Scheduler()
        scheduler.every(0.05, lambda: runs.append(time.monotonic()), name="tick")
        await scheduler.start()
        try:
            deadline = time.monotonic() + 5
            while len(runs) < 3 and time.monotonic() < deadline:
                await asyncio.sleep(0.01)
        finally:
            await scheduler.close()
        self.assertGreaterEqual(len(runs), 3)
        self.assertGreaterEqual(runs[2] - runs[1], 0.04)

    async def test_a_sync_job_runs_off_the_event_loop(self):
        job_thread = []
        scheduler = server.Scheduler()
        scheduler.every(60, lambda: job_thread.append(threading.get_ident()), name="sync")
        await scheduler.start()
        try:
            for _ in range(500):
                if job_thread:
                    break
                await asyncio.sleep(0.01)
        finally:
            await scheduler.close()
        self.assertEqual(len(job_thread), 1)
        self.assertNotEqual(job_thread[0], threading.get_ident())

    async def test_an_async_job_is_awaited(self):
        done = asyncio.Event()

        async def job():
            done.set()

        scheduler = server.Scheduler()
        scheduler.every(60, job, name="async")
        await scheduler.start()
        try:
            await asyncio.wait_for(done.wait(), 5)
        finally:
            await scheduler.close()

    async def test_a_failing_job_is_logged_and_keeps_its_schedule(self):
        runs = []

        def job():
            runs.append(1)
            raise RuntimeError("boom")

        scheduler = server.Scheduler()
        scheduler.every(0.02, job, name="broken")
        with self.assertLogs("duet_mailbox.server", level="ERROR") as caught:
            await scheduler.start()
            try:
                deadline = time.monotonic() + 5
                while len(runs) < 2 and time.monotonic() < deadline:
                    await asyncio.sleep(0.01)
            finally:
                await scheduler.close()
        self.assertGreaterEqual(len(runs), 2)
        self.assertIn("broken", caught.output[0])

    async def test_close_stops_every_job(self):
        runs = []
        scheduler = server.Scheduler()
        scheduler.every(0.01, lambda: runs.append(1), name="tick")
        await scheduler.start()
        await asyncio.sleep(0.05)
        await scheduler.close()
        count = len(runs)
        await asyncio.sleep(0.05)
        self.assertEqual(len(runs), count)


class MailboxCase(unittest.TestCase):
    def setUp(self):
        self.tmp = short_tmp()
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.layout = config.ensure_state_dir(self.tmp / "s")
        self.settings = config.Config(token="tok", port=8932)
        config.save(self.settings, self.layout.config)

    def client(self, mailbox) -> TestClient:
        client = TestClient(mailbox.app(), base_url="http://127.0.0.1:8932")
        client.__enter__()
        self.addCleanup(client.__exit__, None, None, None)
        return client


class LifespanTest(MailboxCase):
    def test_store_socket_and_http_come_up_together(self):
        mailbox = make_mailbox(self.layout, self.settings)
        client = self.client(mailbox)
        self.assertEqual(mailbox.store.schema_version(), SCHEMA_VERSION)
        self.assertEqual(stat.S_IMODE(self.layout.sock.stat().st_mode), 0o600)
        self.assertIn("error", ask_socket(self.layout.sock, {"op": "ping", "v": PROTOCOL_VERSION}))
        response = client.post("/duet", json=rpc("tools/list"),
                               headers={"Accept": ACCEPT, "Authorization": "Bearer tok"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(client.post("/duet", json=rpc("tools/list"), headers={"Accept": ACCEPT}).status_code, 401)

    def test_initialize_routes_claude_code_questions_to_the_mailbox(self):
        client = self.client(make_mailbox(self.layout, self.settings))
        params = {"protocolVersion": "2025-06-18", "capabilities": {},
                  "clientInfo": {"name": "duet-test", "version": "0"}}
        response = client.post("/duet", json=rpc("initialize", params),
                               headers={"Accept": ACCEPT, "Authorization": "Bearer tok"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["result"]["instructions"], tools.INSTRUCTIONS)
        self.assertIn("list_sessions", tools.INSTRUCTIONS)

    def test_live_sessions_are_looked_for_every_minute(self):
        found = [sessions.Running(pid=4242, proc_start="Fri Dec  4 13:12:16 2026", cwd="/Users/x/HubSpot",
                                  title="hubspot", updated_at=None)]
        mailbox = make_mailbox(self.layout, self.settings, scan=lambda: found)
        self.assertIn((60, "discover"), [(interval, name) for interval, name, _ in mailbox.scheduler.jobs])
        self.client(mailbox)
        job = dict((name, fn) for _, name, fn in mailbox.scheduler.jobs)["discover"]
        job()
        self.assertEqual([(row.pid, row.title) for row in mailbox.store.live_sessions()], [(4242, "hubspot")])

    def test_a_failing_ps_creates_no_session(self):
        def broken():
            raise protocol.ProcessCheckError("ps failed")

        mailbox = make_mailbox(self.layout, self.settings, scan=broken)
        self.client(mailbox)
        with self.assertLogs("duet_mailbox.server", level="WARNING"):
            mailbox.discover()
        self.assertEqual(mailbox.store.live_sessions(), [])

    def test_shutdown_removes_the_socket_and_closes_the_store(self):
        mailbox = make_mailbox(self.layout, self.settings)
        with TestClient(mailbox.app(), base_url="http://127.0.0.1:8932"):
            self.assertTrue(self.layout.sock.exists())
        self.assertFalse(os.path.lexists(self.layout.sock))
        with self.assertRaises(Exception):
            mailbox.store.schema_version()

    def test_liveness_is_scheduled_every_minute_and_marks_a_dead_session_lost(self):
        mailbox = make_mailbox(self.layout, self.settings)
        self.assertIn((60, "liveness"), [(interval, name) for interval, name, _ in mailbox.scheduler.jobs])
        self.client(mailbox)
        child = subprocess.Popen(["/usr/bin/true"])
        child.wait()
        row, _ = sessions.ensure_session(mailbox.store, pid=child.pid, proc_start="Fri Dec 18 21:00:00 2026",
                                         cwd="/tmp/proj", at=protocol.utc_now())
        job = dict((name, fn) for _, name, fn in mailbox.scheduler.jobs)["liveness"]
        job()
        with mailbox.store.reading() as conn:
            self.assertEqual(conn.execute("SELECT state FROM sessions WHERE id = ?", (row.id,)).fetchone(), ("lost",))

    def until(self, predicate, what):
        deadline = time.monotonic() + 10
        while not predicate():
            self.assertLess(time.monotonic(), deadline, f"not reached within 10 s: {what}")
            time.sleep(0.02)

    def test_a_lost_session_has_its_queue_cut_right_after_the_liveness_pass(self):
        token = "ghp_" + "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(36))
        mailbox = make_mailbox(self.layout, config.Config(token="tok", port=8932, gitleaks=GITLEAKS))
        jobs = {name: fn for _, name, fn in mailbox.scheduler.jobs}
        self.client(mailbox)
        child = subprocess.Popen(["/usr/bin/true"])
        child.wait()
        row, _ = sessions.ensure_session(mailbox.store, pid=child.pid, proc_start="Fri Dec 18 21:00:00 2026",
                                         cwd="/tmp/proj", at=protocol.utc_now())
        mailbox.tools.send(row.name, f"ключ {token}")
        jobs["liveness"]()
        self.until(lambda: mailbox.store.unredacted() == [], "queue cut")
        [item] = mailbox.tools.read_messages()["undelivered"]
        self.assertEqual(item["text"], "ключ [секрет вырезан: github-pat]")

    def test_the_text_a_stopped_mailbox_left_in_the_queue_table_is_cut_at_start(self):
        token = "ghp_" + "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(36))
        first = make_mailbox(self.layout, config.Config(token="tok", port=8932, gitleaks=GITLEAKS))
        self.assertIn((60, "scrub"), [(interval, name) for interval, name, _ in first.scheduler.jobs])
        with TestClient(first.app(), base_url="http://127.0.0.1:8932"):
            row, _ = sessions.ensure_session(first.store, pid=os.getpid(), proc_start=protocol.proc_start(os.getpid()),
                                             cwd="/tmp/proj", at=protocol.utc_now())
            first.tools.send(row.name, f"ключ {token}")
            first.store.claim(row.id, by="stop", at=protocol.utc_now())  # delivered; the journal write never comes
        mailbox = make_mailbox(self.layout, config.Config(token="tok", port=8932, gitleaks=GITLEAKS))
        self.client(mailbox)
        self.until(lambda: mailbox.store.unredacted() == [], "text cut at start")
        with mailbox.store.reading() as conn:
            self.assertEqual(conn.execute("SELECT status, text FROM messages").fetchall(),
                             [("delivered", "ключ [секрет вырезан: github-pat]")])

    def test_retention_is_scheduled_every_hour_and_purges_the_journal(self):
        mailbox = make_mailbox(self.layout, self.settings)
        jobs = {name: (interval, fn) for interval, name, fn in mailbox.scheduler.jobs}
        self.assertEqual(jobs["purge"][0], 3600)
        self.client(mailbox)
        row, _ = sessions.ensure_session(mailbox.store, pid=1, proc_start="x", cwd="/tmp/p", at=protocol.utc_now())
        old = mailbox.store.add_event(session=row.id, kind="prompt", text="старое", at="2026-01-01T00:00:00.000+00:00")
        jobs["purge"][1]()
        with mailbox.store.reading() as conn:
            self.assertIsNone(conn.execute("SELECT 1 FROM events WHERE id = ?", (old,)).fetchone())
            self.assertIsNotNone(conn.execute("SELECT value FROM meta WHERE key = 'last_purge'").fetchone())

    def test_spool_is_taken_at_start_and_then_every_minute(self):
        mailbox = make_mailbox(self.layout, self.settings)
        self.assertIn((60, "spool"), [(interval, name) for interval, name, _ in mailbox.scheduler.jobs])
        request = observe_request("пока почтовый ящик стоял")
        stem = protocol.spool_stem(request["pid"], request["proc_start"])
        (self.layout.spool / (stem + ".jsonl")).write_bytes(json.dumps(request).encode("utf-8") + b"\n")
        self.client(mailbox)
        deadline = time.monotonic() + 10
        while list(self.layout.spool.iterdir()) and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(list(self.layout.spool.iterdir()), [])
        with mailbox.store.reading() as conn:
            self.assertEqual(conn.execute("SELECT kind, at FROM events").fetchall(), [("prompt", request["at"])])

    def test_without_gitleaks_the_mailbox_still_starts_and_says_why(self):
        settings = config.Config(token="tok", port=8932, gitleaks=str(self.tmp / "no-gitleaks"))
        with self.assertLogs("duet_mailbox.server", level="WARNING") as caught:
            mailbox = make_mailbox(self.layout, settings)
        self.assertIn("gitleaks", "\n".join(caught.output))
        self.client(mailbox)
        self.assertEqual(mailbox.store.schema_version(), SCHEMA_VERSION)
        self.assertEqual(ask_socket(self.layout.sock, observe_request("секрет или нет — не узнать")), {"ok": True})
        with mailbox.store.reading() as conn:
            self.assertEqual(conn.execute("SELECT kind, text FROM events").fetchall(),
                             [("prompt", redact.NOT_RECORDED)])

    def test_an_observed_prompt_is_read_back_over_http(self):
        settings = config.Config(token="tok", port=8932, gitleaks=GITLEAKS)
        client = self.client(make_mailbox(self.layout, settings))
        self.assertEqual(ask_socket(self.layout.sock, observe_request("почини импорт")), {"ok": True})
        response = client.post("/duet", json=rpc("tools/call", {"name": "read_messages", "arguments": {}}),
                               headers={"Accept": ACCEPT, "Authorization": "Bearer tok"})
        [group] = response.json()["result"]["structuredContent"]["sessions"]
        self.assertEqual([(event["kind"], event["text"]) for event in group["events"]], [("prompt", "почини импорт")])


class DeliveryChainTest(MailboxCase):
    """send over HTTP -> queue -> system-python hook.py deliver and wait -> the session's stdout and stderr."""

    FRAME = "Сообщение автора через Duet:"

    def setUp(self):
        super().setUp()
        self.mailbox = make_mailbox(self.layout, config.Config(token="tok", port=8932, gitleaks=GITLEAKS))
        self.http = self.client(self.mailbox)
        self.env = {"PATH": "/nonexistent", "HOME": str(self.tmp), "DUET_MAILBOX_HOME": str(self.layout.home),
                    "CLAUDE_CODE_SESSION_ATTENDED": "1", "CLAUDE_CODE_ENTRYPOINT": "cli",
                    "CLAUDE_PID": str(os.getpid())}

    def hook(self, op, payload, background=False):
        command = ["/usr/bin/python3", "-I", str(ROOT / "hook.py"), op]
        if background:
            given = self.tmp / "wait-input.json"
            given.write_text(json.dumps(payload), encoding="utf-8")
            with open(str(given), "rb") as stdin:
                proc = subprocess.Popen(command, stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                        env=self.env)
            self.addCleanup(lambda: proc.poll() is None and proc.kill())
            return proc
        return subprocess.run(command, input=json.dumps(payload).encode(), env=self.env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=20)

    def call(self, name, arguments):
        response = self.http.post("/duet", json=rpc("tools/call", {"name": name, "arguments": arguments}),
                                  headers={"Accept": ACCEPT, "Authorization": "Bearer tok"})
        result = response.json()["result"]
        self.assertFalse(result["isError"], result)
        return result["structuredContent"]

    def journal(self):
        with self.mailbox.store.reading() as conn:
            return conn.execute("SELECT kind, text, reply_to FROM events ORDER BY id").fetchall()

    def until(self, predicate, what):
        deadline = time.monotonic() + 10
        while not predicate():
            self.assertLess(time.monotonic(), deadline, what)
            time.sleep(0.02)

    def test_a_message_reaches_a_working_session_at_its_stop_and_an_idle_one_through_its_waiter(self):
        stop = {"hook_event_name": "Stop", "session_id": "conv-1", "cwd": "/Users/x/proj", "version": "2.1.352"}
        prompt = {"hook_event_name": "UserPromptSubmit", "session_id": "conv-1", "cwd": "/Users/x/proj",
                  "prompt": "почини импорт", "version": "2.1.352"}
        self.assertEqual(self.hook("observe", prompt).returncode, 0)
        [session] = self.call("list_sessions", {})["sessions"]

        first = self.call("send", {"to": session["name"], "text": "проверь сборку"})
        self.assertEqual((first["status"], first["session_state"]), ("queued", "working"))
        ended = self.hook("deliver", dict(stop, last_assistant_message="импорт починен", stop_hook_active=False))
        self.assertEqual(json.loads(ended.stdout), {"decision": "block", "reason": self.FRAME + "\nпроверь сборку"})

        self.hook("deliver", dict(stop, last_assistant_message="сборка зелёная", stop_hook_active=True))
        waiter = self.hook("wait", dict(stop, last_assistant_message="сборка зелёная"), background=True)
        self.until(lambda: self.mailbox.delivery.waiting, "the waiter registered")
        second = self.call("send", {"to": session["name"], "text": "выложи отчёт"})
        self.assertEqual(second["session_state"], "idle")
        out, err = waiter.communicate(timeout=10)
        self.assertEqual((waiter.returncode, out), (2, b""), err)
        self.assertEqual(err.decode("utf-8").strip(), self.FRAME + "\nвыложи отчёт")

        expected = [("prompt", "почини импорт", None), ("result", "импорт починен", None),
                    ("from_duet", "проверь сборку", None), ("result", "сборка зелёная", first["message_id"]),
                    ("from_duet", "выложи отчёт", None)]
        self.until(lambda: len(self.journal()) == len(expected), "the journal of both deliveries")
        self.assertEqual(self.journal(), expected)
        self.assertEqual(list(self.layout.spool.iterdir()), [], "a hook fell back to the spool")


class LoggingTest(unittest.TestCase):
    def test_mailbox_log_rotates_by_size(self):
        tmp = short_tmp()
        self.addCleanup(shutil.rmtree, str(tmp), True)
        layout = config.ensure_state_dir(tmp / "s")
        root = logging.getLogger()
        before = (list(root.handlers), root.level, logging.getLogger("mcp").level)
        handler = server.configure_logging(layout)

        def restore():
            root.removeHandler(handler)
            handler.close()
            root.setLevel(before[1])
            logging.getLogger("mcp").setLevel(before[2])

        self.addCleanup(restore)
        self.assertIsInstance(handler, logging.handlers.RotatingFileHandler)
        self.assertGreater(handler.maxBytes, 0)
        self.assertGreater(handler.backupCount, 0)
        logging.getLogger("duet_mailbox.server").warning("проверка")
        handler.flush()
        self.assertIn("проверка", (layout.logs / "mailbox.log").read_text(encoding="utf-8"))


class ProcessTest(unittest.TestCase):
    """server.py as launchd runs it: its own process, SIGTERM to stop."""

    def start(self, **settings):
        tmp = short_tmp()
        self.addCleanup(shutil.rmtree, str(tmp), True)
        layout = config.ensure_state_dir(tmp / "s")
        self.port = free_port()
        config.save(config.Config(token=PROCESS_TOKEN, port=self.port, **settings), layout.config)
        self.env = dict(os.environ, DUET_MAILBOX_HOME=str(layout.home))
        proc = subprocess.Popen([sys.executable, str(ROOT / "server.py")], env=self.env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT)
        self.addCleanup(proc.stdout.close)

        def stop():
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=10)

        self.addCleanup(stop)
        deadline = time.monotonic() + 30
        status = None
        while time.monotonic() < deadline and proc.poll() is None:
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{self.port}/duet", timeout=1)
            except urllib.error.HTTPError as exc:
                status = exc.code
                break
            except OSError:
                time.sleep(0.1)
        self.assertEqual(status, 401, proc.stdout.read().decode() if proc.poll() is not None else "")
        return proc, layout

    def post(self, body: dict) -> dict:
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/duet", data=json.dumps(body).encode(), method="POST",
            headers={"Accept": ACCEPT, "Content-Type": "application/json",
                     "Authorization": f"Bearer {PROCESS_TOKEN}"})
        with urllib.request.urlopen(request, timeout=5) as response:
            self.assertEqual(response.status, 200)
            return json.loads(response.read())

    def test_the_chain_from_the_hook_to_duet(self):
        """System-python hook.py -> socket -> journal -> read_messages over HTTP -> duetctl.py status."""
        proc, layout = self.start(gitleaks=GITLEAKS)
        token = "ghp_" + "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(36))
        hook_env = {"PATH": "/nonexistent", "HOME": str(layout.home.parent), "DUET_MAILBOX_HOME": str(layout.home),
                    "CLAUDE_CODE_SESSION_ATTENDED": "1", "CLAUDE_CODE_ENTRYPOINT": "cli",
                    "CLAUDE_PID": str(os.getpid())}
        payload = {"hook_event_name": "UserPromptSubmit", "session_id": "conv-1", "cwd": "/Users/x/proj",
                   "prompt": f"почини импорт, ключ {token}", "version": "2.1.352"}
        hook = subprocess.run(["/usr/bin/python3", "-I", str(ROOT / "hook.py"), "observe"],
                              input=json.dumps(payload).encode(), env=hook_env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=20)
        self.assertEqual((hook.returncode, hook.stdout, hook.stderr), (0, b"", b""))
        self.assertEqual(list(layout.spool.iterdir()), [], "the hook fell back to the spool")
        answer = self.post(rpc("tools/call", {"name": "read_messages", "arguments": {}}))
        [group] = answer["result"]["structuredContent"]["sessions"]
        [event] = group["events"]
        self.assertEqual(event["text"], "почини импорт, ключ [секрет вырезан: github-pat]")
        ctl = subprocess.run([sys.executable, str(ROOT / "duetctl.py"), "status"], env=self.env,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        out = ctl.stdout.decode()
        self.assertEqual(ctl.returncode, 0, out + ctl.stderr.decode())
        self.assertIn("сокет: отвечает", out)
        self.assertIn("journal_events: 1", out)
        self.assertNotIn(PROCESS_TOKEN, out)

    def test_starts_serves_and_stops_cleanly(self):
        proc, layout = self.start()
        self.assertIn("result", self.post(rpc("tools/list")))
        self.assertIn("error", ask_socket(layout.sock, {"op": "ping", "v": PROTOCOL_VERSION}))
        proc.send_signal(signal.SIGTERM)
        # uvicorn shuts down gracefully, then re-raises the signal it caught: launchd sees a SIGTERM exit.
        self.assertIn(proc.wait(timeout=15), (0, -signal.SIGTERM))
        self.assertFalse(os.path.lexists(layout.sock))
        log = (layout.logs / "mailbox.log").read_text(encoding="utf-8")
        self.assertIn("mailbox stopped", log)
        self.assertIn("gitleaks", log)  # not configured: texts will not be recorded, said once at start
        self.assertNotIn(" ERROR ", log)
        for path in (layout.logs / "mailbox.log", layout.db):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode) & 0o077, 0, path)

    def test_a_request_left_open_does_not_hold_the_stop(self):
        """A request whose client never finishes it (two cloudflared connections, acceptance 2026-12-20) must not
        stall SIGTERM: launchd kills the `uv` wrapper about 5 s after it, and a server still draining then outlives
        it holding the hook socket, so every restart fails with «another mailbox answers»."""
        proc, layout = self.start()
        held = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        self.addCleanup(held.close)
        held.sendall((f"POST /duet HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\nAccept: {ACCEPT}\r\n"
                      f"Content-Type: application/json\r\nAuthorization: Bearer {PROCESS_TOKEN}\r\n"
                      "Content-Length: 1000\r\n\r\n{\"jsonrpc\"").encode())
        time.sleep(0.5)  # the request cycle has started and waits for the rest of the body
        started = time.monotonic()
        proc.send_signal(signal.SIGTERM)
        self.assertIn(proc.wait(timeout=15), (0, -signal.SIGTERM))
        self.assertLess(time.monotonic() - started, 4)
        self.assertFalse(os.path.lexists(layout.sock))

    def test_a_config_wider_than_0600_stops_the_start_with_the_reason(self):
        tmp = short_tmp()
        self.addCleanup(shutil.rmtree, str(tmp), True)
        layout = config.ensure_state_dir(tmp / "s")
        config.save(config.Config(token="tok-value-never-logged", port=free_port()), layout.config)
        os.chmod(layout.config, 0o644)
        env = dict(os.environ, DUET_MAILBOX_HOME=str(layout.home))
        proc = subprocess.run([sys.executable, str(ROOT / "server.py")], env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=30)
        self.assertNotEqual(proc.returncode, 0)
        log = (layout.logs / "mailbox.log").read_text(encoding="utf-8")
        self.assertIn("0644", log)
        self.assertNotIn("tok-value-never-logged", log + proc.stdout.decode())


if __name__ == "__main__":
    unittest.main()
