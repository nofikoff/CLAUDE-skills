"""hook.py (contracts/hook-socket.md, contracts/settings-hooks.md).

Runs under /usr/bin/python3 3.9 as well as under uv: keep the syntax 3.9. Every case starts the hook as Claude Code
does, `/usr/bin/python3 -I hook.py <op>`, with PATH=/nonexistent and an environment built from scratch, so the
CLAUDE_* variables of the session running the tests never leak in.
"""
import json
import os
import shutil
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from duet_mailbox import PROTOCOL_VERSION, config, protocol  # noqa: E402

HOOK = ROOT / "hook.py"
PYTHON = "/usr/bin/python3"
ME = os.getpid()
MY_START = protocol.proc_start(ME)
FRAME = "Сообщение автора через Duet:"
# Answers a FakeMailbox gives instead of a line: keep the connection until the client leaves or the test ends;
# close it unanswered, as a restarting mailbox does.
HOLD = "hold"
CLOSE = "close"


class FakeMailbox:
    """A unix socket server in a thread: records each request line and answers as told."""

    def __init__(self, path, answer=None, silent=False):
        self.requests = []
        self.times = []  # time.monotonic() of each request
        self.held = []  # silent or HOLD: seconds each client kept the connection after its request
        self.answer = answer or (lambda request: {"ok": True})
        self.silent = silent
        self.release = threading.Event()
        outer = self

        class Handler(socketserver.StreamRequestHandler):
            def hold(self):
                received = time.monotonic()
                self.connection.settimeout(0.05)
                while not outer.release.is_set():
                    try:
                        if not self.connection.recv(1):
                            break  # the client left
                    except socket.timeout:
                        continue
                    except OSError:
                        break
                outer.held.append(time.monotonic() - received)

            def handle(self):
                line = self.rfile.readline()
                if not line:
                    return
                outer.requests.append(json.loads(line.decode("utf-8")))
                outer.times.append(time.monotonic())
                if outer.silent:
                    received = time.monotonic()
                    self.connection.settimeout(5)
                    try:
                        self.rfile.read(1)  # returns at the client's close, or times out after 5 s
                    except OSError:
                        pass
                    outer.held.append(time.monotonic() - received)
                    return
                reply = outer.answer(outer.requests[-1])
                if reply == HOLD:
                    self.hold()
                elif reply != CLOSE:
                    self.wfile.write(json.dumps(reply).encode("utf-8") + b"\n")

        self.server = socketserver.ThreadingUnixStreamServer(str(path), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def stop(self):
        self.release.set()
        self.server.shutdown()
        self.server.server_close()


class HookCase(unittest.TestCase):
    def setUp(self):
        # Short: a unix socket path is limited to 104 bytes on macOS.
        self.tmp = Path(tempfile.mkdtemp(prefix="duet-", dir="/tmp"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.state = self.tmp / "s"
        self.layout = config.ensure_state_dir(self.state)
        config.save(config.Config(token="t"), self.layout.config)

    def mailbox(self, **kwargs):
        box = FakeMailbox(self.layout.sock, **kwargs)
        self.addCleanup(box.stop)
        return box

    def env(self, **extra):
        env = {
            "PATH": "/nonexistent",
            "HOME": str(self.tmp),
            "DUET_MAILBOX_HOME": str(self.state),
            "CLAUDE_CODE_SESSION_ATTENDED": "1",
            "CLAUDE_CODE_ENTRYPOINT": "cli",
            "CLAUDE_PID": str(ME),
        }
        env.update(extra)
        return {key: value for key, value in env.items() if value is not None}

    def run_hook(self, op, payload=None, raw=None, **env):
        data = raw if raw is not None else json.dumps(payload if payload is not None else {}).encode("utf-8")
        started = time.monotonic()
        proc = subprocess.run([PYTHON, "-I", str(HOOK), op], input=data, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, env=self.env(**env), cwd=str(self.tmp), timeout=20)
        return proc, time.monotonic() - started

    def start_hook(self, op, payload, **env):
        """The hook in the background, as `asyncRewake` runs `wait`; stdin from a file, so communicate() works."""
        given = self.tmp / "hook-input.json"
        given.write_text(json.dumps(payload), encoding="utf-8")
        with open(str(given), "rb") as stdin:
            proc = subprocess.Popen([PYTHON, "-I", str(HOOK), op], stdin=stdin, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, env=self.env(**env), cwd=str(self.tmp))

        def stop():
            if proc.poll() is None:
                proc.kill()
            proc.communicate(timeout=10)

        self.addCleanup(stop)
        return proc

    def until(self, predicate, what, timeout=10):
        deadline = time.monotonic() + timeout
        while not predicate():
            if time.monotonic() > deadline:
                self.fail("not reached within %g s: %s" % (timeout, what))
            time.sleep(0.01)

    def assert_quiet_exit(self, proc):
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, b"")
        self.assertEqual(proc.stderr, b"")

    def spool_lines(self, pid=ME, start=MY_START):
        path = self.layout.spool / (protocol.spool_stem(pid, start) + ".jsonl")
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def hook_log(self):
        path = self.layout.logs / "hook.log"
        return path.read_text(encoding="utf-8") if path.exists() else ""


def prompt(text="почини импорт", **extra):
    payload = {"hook_event_name": "UserPromptSubmit", "session_id": "conv-1", "cwd": "/Users/x/proj",
               "prompt": text, "session_title": "Импорт", "version": "2.1.352"}
    payload.update(extra)
    return payload


def stop(text="готово", active=False, **extra):
    payload = {"hook_event_name": "Stop", "session_id": "conv-1", "cwd": "/Users/x/proj",
               "last_assistant_message": text, "stop_hook_active": active, "version": "2.1.352"}
    payload.update(extra)
    return payload


def batch(*texts):
    return {"messages": [{"id": n, "text": text} for n, text in enumerate(texts, start=1)]}


class InstallationTest(HookCase):
    def test_no_state_dir_exits_at_once_and_creates_nothing(self):
        shutil.rmtree(str(self.state))
        proc, _ = self.run_hook("observe", prompt())
        self.assert_quiet_exit(proc)
        self.assertFalse(self.state.exists())

    def test_no_config_json_exits_without_socket_or_spool(self):
        box = self.mailbox()
        self.layout.config.unlink()
        proc, _ = self.run_hook("observe", prompt())
        self.assert_quiet_exit(proc)
        self.assertEqual(box.requests, [])
        self.assertEqual(list(self.layout.spool.iterdir()), [])


class FailureTest(HookCase):
    def test_an_exception_is_logged_and_the_exit_is_0(self):
        proc, _ = self.run_hook("observe", raw=b"{not json")
        self.assert_quiet_exit(proc)
        self.assertIn("JSONDecodeError", self.hook_log())
        self.assertEqual(os.stat(self.layout.logs / "hook.log").st_mode & 0o777, 0o600)

    def test_an_unknown_subcommand_is_logged_and_the_exit_is_0(self):
        proc, _ = self.run_hook("teleport", prompt())
        self.assert_quiet_exit(proc)
        self.assertIn("teleport", self.hook_log())

    def test_a_missing_logs_dir_is_recreated_for_the_log(self):
        shutil.rmtree(str(self.layout.logs))
        proc, _ = self.run_hook("observe", raw=b"[]")
        self.assert_quiet_exit(proc)
        self.assertIn("not a JSON object", self.hook_log())


class SelectionTest(HookCase):
    def assert_dropped(self, payload=None, **env):
        box = self.mailbox()
        proc, _ = self.run_hook("observe", payload or prompt(), **env)
        self.assert_quiet_exit(proc)
        self.assertEqual(box.requests, [])
        self.assertEqual(list(self.layout.spool.iterdir()), [])

    def test_headless_run_is_dropped(self):
        self.assert_dropped(CLAUDE_CODE_SESSION_ATTENDED="0", CLAUDE_CODE_ENTRYPOINT="sdk-cli")

    def test_sdk_entrypoint_is_dropped_even_when_attended(self):
        self.assert_dropped(CLAUDE_CODE_ENTRYPOINT="sdk-ts")

    def test_subagent_event_is_dropped(self):
        self.assert_dropped(prompt(agent_id="agent-7", agent_type="implementer"))

    def test_without_attended_flag_an_sdk_entrypoint_is_dropped(self):
        self.assert_dropped(CLAUDE_CODE_SESSION_ATTENDED=None, CLAUDE_CODE_ENTRYPOINT="sdk-cli")

    def test_without_attended_flag_a_cli_entrypoint_is_kept(self):
        box = self.mailbox()
        proc, _ = self.run_hook("observe", prompt(), CLAUDE_CODE_SESSION_ATTENDED=None)
        self.assert_quiet_exit(proc)
        self.assertEqual(len(box.requests), 1)

    def test_without_either_variable_the_event_is_dropped(self):
        self.assert_dropped(CLAUDE_CODE_SESSION_ATTENDED=None, CLAUDE_CODE_ENTRYPOINT=None)

    def test_an_empty_agent_id_is_not_a_subagent(self):
        box = self.mailbox()
        proc, _ = self.run_hook("observe", prompt(agent_id=None))
        self.assert_quiet_exit(proc)
        self.assertEqual(len(box.requests), 1)


class RequestTest(HookCase):
    def observe(self, payload, **env):
        box = self.mailbox()
        proc, _ = self.run_hook("observe", payload, **env)
        self.assert_quiet_exit(proc)
        self.assertEqual(len(box.requests), 1, self.hook_log())
        self.assertEqual(self.spool_lines(), [])
        return box.requests[0]

    def test_common_fields(self):
        request = self.observe(prompt(), CLAUDE_CONFIG_DIR="/Users/x/.cswap/profiles/work/")
        self.assertEqual(request["op"], "observe")
        self.assertEqual(request["v"], PROTOCOL_VERSION)
        self.assertEqual(request["pid"], ME)
        self.assertEqual(request["proc_start"], MY_START)
        self.assertEqual(request["session_id"], "conv-1")
        self.assertEqual(request["cwd"], "/Users/x/proj")
        self.assertEqual(request["cc_version"], "2.1.352")
        self.assertRegex(request["at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}\+00:00$")
        # cswap switches accounts inside a running session, so the config directory describes no session.
        self.assertNotIn("account", request)

    def test_cwd_is_the_directory_the_session_started_in(self):
        moved = dict(prompt(), cwd="/Users/x/proj/mobile/docs/_local/reports")
        self.assertEqual(self.observe(moved, CLAUDE_PROJECT_DIR="/Users/x/proj")["cwd"], "/Users/x/proj")

    def test_without_a_project_dir_the_input_cwd_is_kept(self):
        self.assertEqual(self.observe(prompt(), CLAUDE_PROJECT_DIR="")["cwd"], "/Users/x/proj")

    def test_each_event_carries_its_own_uid(self):
        box = self.mailbox()
        for _ in range(2):
            self.assert_quiet_exit(self.run_hook("observe", prompt())[0])
        first, second = box.requests
        for request in (first, second):
            self.assertRegex(request["uid"], r"^[0-9a-f]{32}$")
        self.assertNotEqual(first["uid"], second["uid"])

    def test_absent_version_is_null(self):
        payload = prompt()
        del payload["version"]
        request = self.observe(payload)
        self.assertIsNone(request["cc_version"])

    def test_prompt(self):
        request = self.observe(prompt("почини импорт"))
        self.assertEqual((request["event"], request["text"], request["title"]),
                         ("UserPromptSubmit", "почини импорт", "Импорт"))

    def test_stop_carries_the_last_assistant_message(self):
        request = self.observe({"hook_event_name": "Stop", "session_id": "c", "cwd": "/p",
                                "last_assistant_message": "готово", "stop_hook_active": False})
        self.assertEqual((request["event"], request["text"]), ("Stop", "готово"))

    def test_notification_carries_message_and_type(self):
        request = self.observe({"hook_event_name": "Notification", "session_id": "c", "cwd": "/p",
                                "message": "нужно разрешение", "notification_type": "permission_prompt"})
        self.assertEqual(request["text"], "нужно разрешение")
        self.assertEqual(request["detail"], {"notification_type": "permission_prompt"})

    def test_session_start_and_end_details(self):
        start = self.observe({"hook_event_name": "SessionStart", "session_id": "c", "cwd": "/p",
                              "source": "clear"})
        self.assertEqual(start["detail"], {"source": "clear"})
        self.assertIsNone(start["text"])

    def test_unknown_event_passes_its_known_fields(self):
        request = self.observe({"hook_event_name": "Teleport", "session_id": "c", "cwd": "/p",
                                "message": "новое", "reason": "x", "extra": {"a": 1}})
        self.assertEqual((request["event"], request["text"], request["detail"]), ("Teleport", "новое",
                                                                                  {"reason": "x"}))
        self.assertNotIn("extra", request)

    def test_invalid_bytes_are_replaced(self):
        box = self.mailbox()
        raw = b'{"hook_event_name": "UserPromptSubmit", "session_id": "c", "cwd": "/p", "prompt": "a\xffb"}'
        proc, _ = self.run_hook("observe", raw=raw)
        self.assert_quiet_exit(proc)
        self.assertEqual(box.requests[0]["text"], "a\ufffdb")

    def test_long_text_is_clipped_before_the_socket(self):
        request = self.observe(prompt("жж " * 20000))
        self.assertLessEqual(len(request["text"].encode("utf-8")), protocol.MAX_TEXT_BYTES)
        self.assertTrue(request["text"].endswith("[усечено: исходно 98 КБ]"))
        self.assertEqual(request["text"].split()[0], "жж")
        self.assertGreater(len(request["text"].encode("utf-8")), protocol.MAX_TEXT_BYTES - 64)  # cut at a word

    def test_without_claude_pid_the_nearest_claude_ancestor_is_the_session(self):
        box = self.mailbox()
        link = self.tmp / "claude"
        os.symlink("/bin/bash", str(link))
        # `; exit $?` keeps bash as the hook's parent instead of exec-ing into it.
        shell = subprocess.Popen([str(link), "-c", '"{}" -I "{}" observe; exit $?'.format(PYTHON, HOOK)],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 env=self.env(CLAUDE_PID=None), cwd=str(self.tmp))
        shell_start = protocol.proc_start(shell.pid)  # alive: the hook under it waits for stdin
        out, err = shell.communicate(json.dumps(prompt()).encode("utf-8"), timeout=20)
        self.assertEqual((shell.returncode, out, err), (0, b"", b""))
        self.assertEqual(len(box.requests), 1, self.hook_log())
        self.assertEqual(box.requests[0]["pid"], shell.pid)
        self.assertEqual(box.requests[0]["proc_start"], shell_start)

    def test_no_claude_process_anywhere_is_logged_and_dropped(self):
        # Every child of the test runner descends from the Claude Code session that may run it: the hook is
        # detached to launchd first, so its only ancestors are a bash and pid 1.
        box = self.mailbox()
        given, out, rc = self.tmp / "in.json", self.tmp / "out", self.tmp / "rc"
        given.write_text(json.dumps(prompt()), encoding="utf-8")
        script = '( /bin/sleep 0.3; "{}" -I "{}" observe < "{}" > "{}" 2>&1; echo $? > "{}" ) & exit 0'.format(
            PYTHON, HOOK, given, out, rc)
        subprocess.run(["/bin/bash", "-c", script], env=self.env(CLAUDE_PID=None), timeout=10)
        deadline = time.monotonic() + 15
        while not (rc.exists() and rc.read_text().strip()) and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertEqual(rc.read_text().strip(), "0")
        self.assertEqual(out.read_bytes(), b"")
        self.assertEqual(box.requests, [])
        self.assertIn("no claude process", self.hook_log())


class SessionNameTest(HookCase):
    """A session without `session_title` in the input still has the name Claude Code keeps for it.

    Every case points HOME or CLAUDE_CONFIG_DIR into the temporary directory, never at the author's real
    `~/.claude/sessions`.
    """

    def setUp(self):
        super().setUp()
        self.profile = self.tmp / "profile"

    def write_session_file(self, content, pid=ME, profile=None):
        folder = (profile or self.profile) / "sessions"
        folder.mkdir(parents=True, exist_ok=True)
        data = content if isinstance(content, bytes) else json.dumps(content).encode("utf-8")
        (folder / ("%d.json" % pid)).write_bytes(data)

    def unnamed(self):
        payload = prompt()
        del payload["session_title"]
        return payload

    def observe(self, payload=None, **env):
        box = self.mailbox()
        proc, _ = self.run_hook("observe", payload or self.unnamed(), **env)
        self.assert_quiet_exit(proc)
        self.assertEqual(len(box.requests), 1, self.hook_log())
        self.assertEqual(self.spool_lines(), [])
        return box.requests[0]

    def test_the_auto_name_of_the_session_file_is_the_title(self):
        self.write_session_file({"pid": ME, "name": "Импорт заказов", "nameSource": "auto"})
        request = self.observe(CLAUDE_CONFIG_DIR=str(self.profile))
        self.assertEqual(request["title"], "Импорт заказов")

    def test_without_a_config_dir_the_file_is_read_from_home_dot_claude(self):
        self.write_session_file({"name": "Из домашнего профиля"}, profile=self.tmp / ".claude")
        self.assertEqual(self.observe()["title"], "Из домашнего профиля")

    def test_the_title_of_the_input_wins_over_the_file(self):
        self.write_session_file({"name": "сгенерированное"})
        request = self.observe(prompt(session_title="выбрано автором"), CLAUDE_CONFIG_DIR=str(self.profile))
        self.assertEqual(request["title"], "выбрано автором")

    def test_an_empty_title_of_the_input_falls_back_to_the_file(self):
        self.write_session_file({"name": "сгенерированное"})
        request = self.observe(prompt(session_title=""), CLAUDE_CONFIG_DIR=str(self.profile))
        self.assertEqual(request["title"], "сгенерированное")

    def test_the_file_of_another_process_is_not_read(self):
        self.write_session_file({"name": "чужая сессия"}, pid=ME + 1)
        self.assertIsNone(self.observe(CLAUDE_CONFIG_DIR=str(self.profile))["title"])

    def test_no_file_means_no_title_and_a_quiet_exit(self):
        self.assertIsNone(self.observe(CLAUDE_CONFIG_DIR=str(self.profile))["title"])
        self.assertEqual(self.hook_log(), "")

    def test_a_file_that_cannot_give_a_name_means_no_title_and_the_event_still_arrives(self):
        cases = {
            "broken JSON": b"{not json",
            "not an object": b'["name"]',
            "no name": b'{"nameSource": "auto"}',
            "name is not a string": b'{"name": 7}',
            "name is null": b'{"name": null}',
            "name is blank": b'{"name": "  "}',
            "empty file": b"",
            # Under the read limit, so the parser itself hits the recursion limit.
            "nested past the recursion limit": b"[" * 30000 + b"]" * 30000,
        }
        box = self.mailbox()
        for sent, (label, content) in enumerate(cases.items(), start=1):
            with self.subTest(label):
                self.write_session_file(content)
                proc, _ = self.run_hook("observe", self.unnamed(), CLAUDE_CONFIG_DIR=str(self.profile))
                self.assert_quiet_exit(proc)
                self.assertEqual(len(box.requests), sent)
                self.assertIsNone(box.requests[-1]["title"])
        self.assertEqual(self.spool_lines(), [])
        self.assertEqual(self.hook_log(), "")

    def test_invalid_bytes_in_the_name_are_replaced(self):
        self.write_session_file(b'{"name": "a\xffb"}')
        self.assertEqual(self.observe(CLAUDE_CONFIG_DIR=str(self.profile))["title"], "a\ufffdb")

    def test_a_directory_in_place_of_the_file_means_no_title(self):
        (self.profile / "sessions" / ("%d.json" % ME)).mkdir(parents=True)
        self.assertIsNone(self.observe(CLAUDE_CONFIG_DIR=str(self.profile))["title"])

    def test_a_fifo_in_place_of_the_file_means_no_title_and_no_wait(self):
        # Opened for reading, a FIFO waits for a writer that never comes: the run would end at the 20 s timeout of
        # run_hook instead of answering within its budgets.
        folder = self.profile / "sessions"
        folder.mkdir(parents=True)
        os.mkfifo(str(folder / ("%d.json" % ME)))
        started = time.monotonic()
        self.assertIsNone(self.observe(CLAUDE_CONFIG_DIR=str(self.profile))["title"])
        self.assertLess(time.monotonic() - started, 10)
        self.assertEqual(self.hook_log(), "")

    def test_a_file_past_the_read_limit_is_cut_and_yields_no_title(self):
        # One bounded read: a megabyte of padding must neither be loaded nor parsed.
        self.write_session_file(b'{"name": "x", "pad": "' + b"a" * (1 << 20) + b'"}')
        self.assertIsNone(self.observe(CLAUDE_CONFIG_DIR=str(self.profile))["title"])

    def test_a_name_just_under_the_read_limit_arrives_within_the_text_limit(self):
        # Past the read limit there is no name at all (the case above), so the clip of the request never has
        # a file title to cut; this pins that the two limits leave no gap between them.
        self.write_session_file({"name": "a" * 60000})
        title = self.observe(CLAUDE_CONFIG_DIR=str(self.profile))["title"]
        self.assertEqual(len(title), 60000)
        self.assertLessEqual(len(title.encode("utf-8")), protocol.MAX_TEXT_BYTES)

    def test_deliver_carries_the_file_title_too(self):
        self.write_session_file({"name": "Импорт заказов"})
        box = self.mailbox(answer=lambda request: {"messages": []})
        proc, _ = self.run_hook("deliver", stop(), CLAUDE_CONFIG_DIR=str(self.profile))
        self.assert_quiet_exit(proc)
        self.assertEqual(box.requests[0]["title"], "Импорт заказов")

    def test_the_spooled_event_keeps_the_file_title(self):
        self.write_session_file({"name": "Импорт заказов"})
        proc, _ = self.run_hook("observe", self.unnamed(), CLAUDE_CONFIG_DIR=str(self.profile))
        self.assert_quiet_exit(proc)
        self.assertEqual([line["title"] for line in self.spool_lines()], ["Импорт заказов"])


class BudgetTest(HookCase):
    # Wall-clock bounds on a whole hook run include interpreter start, which a loaded Mac stretches past any
    # budget: the reply budget is measured on the server side, the bounds here only catch a hang.
    def test_no_mailbox_spools_at_once(self):
        proc, elapsed = self.run_hook("observe", prompt())
        self.assert_quiet_exit(proc)
        lines = self.spool_lines()
        self.assertEqual(len(lines), 1)
        self.assertEqual((lines[0]["op"], lines[0]["event"], lines[0]["text"]),
                         ("observe", "UserPromptSubmit", "почини импорт"))
        self.assertLess(elapsed, 5)

    def test_a_silent_mailbox_is_left_after_the_reply_budget(self):
        box = self.mailbox(silent=True)
        proc, _ = self.run_hook("observe", prompt())
        self.assert_quiet_exit(proc)
        self.assertEqual(len(box.requests), 1)
        self.assertEqual(len(self.spool_lines()), 1)
        deadline = time.monotonic() + 5
        while not box.held and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertGreaterEqual(box.held[0], 0.25)
        self.assertLess(box.held[0], 1.0)  # the server would have held it for 5 s

    def test_write_failed_spools(self):
        self.mailbox(answer=lambda request: {"error": "write_failed"})
        proc, _ = self.run_hook("observe", prompt())
        self.assert_quiet_exit(proc)
        self.assertEqual(len(self.spool_lines()), 1)

    def test_an_internal_error_spools_too(self):
        # The uid makes a repeat harmless, so a handler failure no longer costs the event.
        self.mailbox(answer=lambda request: {"error": "internal"})
        proc, _ = self.run_hook("observe", prompt())
        self.assert_quiet_exit(proc)
        self.assertEqual(len(self.spool_lines()), 1)

    def test_the_spooled_line_keeps_the_uid_the_socket_saw(self):
        box = self.mailbox(silent=True)
        proc, _ = self.run_hook("observe", prompt())
        self.assert_quiet_exit(proc)
        self.assertEqual(self.spool_lines()[0]["uid"], box.requests[0]["uid"])

    def test_an_unsupported_version_answer_neither_spools_nor_fails(self):
        self.mailbox(answer=lambda request: {"error": "unsupported_version"})
        proc, _ = self.run_hook("observe", prompt())
        self.assert_quiet_exit(proc)
        self.assertEqual(self.spool_lines(), [])
        self.assertIn("unsupported_version", self.hook_log())


class SpoolTest(HookCase):
    def stem(self):
        return self.layout.spool / protocol.spool_stem(ME, MY_START)

    def test_spool_file_is_owner_only_and_named_after_the_process(self):
        self.run_hook("observe", prompt())
        path = Path(str(self.stem()) + ".jsonl")
        self.assertRegex(path.name, r"^\d+-\d{8}T\d{6}\.jsonl$")
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_spooled_text_is_clipped_too(self):
        self.run_hook("observe", prompt("жж " * 20000))
        line = (Path(str(self.stem()) + ".jsonl")).read_bytes()
        self.assertLess(len(line), protocol.MAX_TEXT_BYTES + 2048)
        self.assertTrue(self.spool_lines()[0]["text"].endswith("[усечено: исходно 98 КБ]"))

    def test_a_full_file_rotates_and_the_overwritten_lines_are_counted(self):
        current = Path(str(self.stem()) + ".jsonl")
        older = Path(str(self.stem()) + ".1")
        lost = Path(str(self.stem()) + ".lost")
        full = (b'{"op": "observe"}' + b" " * 1000 + b"\n") * 520  # just over 512 KB
        current.write_bytes(full)
        older.write_bytes(b"{}\n" * 7)
        lost.write_bytes(b"3\n")
        proc, _ = self.run_hook("observe", prompt())
        self.assert_quiet_exit(proc)
        self.assertEqual(older.read_bytes(), full)
        self.assertEqual(len(self.spool_lines()), 1)
        self.assertEqual(protocol.lost_count(lost), 10)

    def test_a_file_below_the_limit_grows(self):
        current = Path(str(self.stem()) + ".jsonl")
        current.write_bytes(b'{"op": "observe"}\n')
        self.run_hook("observe", prompt())
        self.assertEqual(len(current.read_bytes().splitlines()), 2)
        self.assertFalse(Path(str(self.stem()) + ".1").exists())


class DeliverTest(HookCase):
    def test_messages_block_the_stop_with_one_framed_text(self):
        box = self.mailbox(answer=lambda request: batch("первое", "второе"))
        proc, _ = self.run_hook("deliver", stop("ответ хода"))
        self.assertEqual((proc.returncode, proc.stderr), (0, b""))
        self.assertEqual(json.loads(proc.stdout.decode("utf-8")),
                         {"decision": "block", "reason": FRAME + "\nпервое\n\nвторое"})
        [request] = box.requests
        self.assertEqual((request["op"], request["result_text"], request["stop_hook_active"]),
                         ("deliver", "ответ хода", False))
        self.assertRegex(request["uid"], r"^[0-9a-f]{32}$")
        self.assertEqual((request["pid"], request["proc_start"], request["session_id"]), (ME, MY_START, "conv-1"))
        self.assertNotIn("text", request)
        self.assertEqual(self.spool_lines(), [])

    def test_an_empty_queue_prints_nothing(self):
        self.mailbox(answer=lambda request: {"messages": []})
        self.assert_quiet_exit(self.run_hook("deliver", stop())[0])

    def test_a_continuation_is_reported_to_the_mailbox(self):
        box = self.mailbox(answer=lambda request: {"messages": []})
        self.assert_quiet_exit(self.run_hook("deliver", stop(active=True))[0])
        self.assertIs(box.requests[0]["stop_hook_active"], True)

    def test_no_mailbox_spools_the_stop_as_an_observe_line(self):
        proc, elapsed = self.run_hook("deliver", stop("ответ хода"))
        self.assert_quiet_exit(proc)
        [line] = self.spool_lines()
        self.assertEqual((line["op"], line["event"], line["text"]), ("observe", "Stop", "ответ хода"))
        self.assertNotIn("result_text", line)
        self.assertNotIn("stop_hook_active", line)
        self.assertLess(elapsed, 5)  # a missing socket fails the connect at once; this bound only catches a hang

    def test_a_silent_mailbox_is_left_after_the_deliver_budget(self):
        box = self.mailbox(silent=True)
        proc, _ = self.run_hook("deliver", stop("ответ хода"))
        self.assert_quiet_exit(proc)
        [line] = self.spool_lines()
        self.assertEqual((line["op"], line["event"], line["text"], line["uid"]),
                         ("observe", "Stop", "ответ хода", box.requests[0]["uid"]))
        self.until(lambda: box.held, "the client left")
        self.assertGreaterEqual(box.held[0], 1.4)
        self.assertLess(box.held[0], 2.0)  # FR-012: the whole synchronous Stop within 2 s

    def test_write_failed_spools_the_stop(self):
        self.mailbox(answer=lambda request: {"error": "write_failed"})
        self.assert_quiet_exit(self.run_hook("deliver", stop("ответ"))[0])
        self.assertEqual([line["event"] for line in self.spool_lines()], ["Stop"])


class WaitTest(HookCase):
    def test_messages_wake_the_session_through_stderr_with_exit_2(self):
        box = self.mailbox(answer=lambda request: batch("первое", "второе"))
        proc, _ = self.run_hook("wait", stop())
        self.assertEqual((proc.returncode, proc.stdout), (2, b""))
        self.assertEqual(proc.stderr.decode("utf-8").strip(), FRAME + "\nпервое\n\nвторое")
        [request] = box.requests
        self.assertEqual((request["op"], request["v"], request["pid"], request["proc_start"], request["session_id"]),
                         ("wait", PROTOCOL_VERSION, ME, MY_START, "conv-1"))
        self.assertRegex(request["at"], r"^\d{4}-\d\d-\d\dT")
        self.assertNotIn("account", request)

    def test_superseded_and_cancel_end_the_wait_quietly(self):
        for answer in ({"superseded": True}, {"cancel": True}):
            with self.subTest(answer=answer):
                box = self.mailbox(answer=lambda request, answer=answer: answer)
                self.assert_quiet_exit(self.run_hook("wait", stop())[0])
                self.assertEqual(len(box.requests), 1)
                box.stop()
                self.layout.sock.unlink()

    def test_the_end_of_the_session_process_ends_the_wait(self):
        box = self.mailbox(answer=lambda request: HOLD)
        session = subprocess.Popen(["/bin/sleep", "60"])
        self.addCleanup(session.wait)
        self.addCleanup(session.kill)
        hook = self.start_hook("wait", stop(), CLAUDE_PID=str(session.pid))
        self.until(lambda: box.requests, "the wait reached the mailbox")
        killed = time.monotonic()
        session.kill()
        session.wait()
        out, err = hook.communicate(timeout=35)
        self.assertEqual((hook.returncode, out, err), (0, b"", b""))
        self.assertLess(time.monotonic() - killed, 30)

    def test_the_deadline_ends_the_wait(self):
        box = self.mailbox(answer=lambda request: HOLD)
        proc, _ = self.run_hook("wait", stop(), DUET_HOOK_WAIT_DEADLINE="1")
        self.assert_quiet_exit(proc)
        self.until(lambda: box.held, "the client left")
        self.assertGreaterEqual(box.held[0], 0.9)

    def test_a_restarted_mailbox_is_rejoined_and_its_message_wakes_the_session(self):
        first = FakeMailbox(self.layout.sock, answer=lambda request: CLOSE)
        self.addCleanup(first.stop)
        hook = self.start_hook("wait", stop())
        self.until(lambda: first.requests, "the first wait")
        first.stop()
        self.layout.sock.unlink()  # down: the hook must neither exit nor spin
        time.sleep(1)
        self.assertIsNone(hook.poll())
        second = self.mailbox(answer=lambda request: batch("после перезапуска"))
        out, err = hook.communicate(timeout=30)
        self.assertEqual((hook.returncode, out), (2, b""), err)
        self.assertEqual(err.decode("utf-8").strip(), FRAME + "\nпосле перезапуска")
        self.assertEqual([request["op"] for request in second.requests], ["wait"])
        self.assertGreaterEqual(second.times[0] - first.times[0], 9.5)  # one try per 10 s

    def test_an_unsupported_version_ends_the_wait_and_is_logged(self):
        self.mailbox(answer=lambda request: {"error": "unsupported_version"})
        self.assert_quiet_exit(self.run_hook("wait", stop())[0])
        self.assertIn("unsupported_version", self.hook_log())

    def test_a_subagent_never_waits(self):
        box = self.mailbox(answer=lambda request: HOLD)
        self.assert_quiet_exit(self.run_hook("wait", stop(agent_id="agent-7"))[0])
        self.assertEqual(box.requests, [])


class SpoolNameTest(unittest.TestCase):
    def test_start_time_becomes_a_compact_stamp(self):
        self.assertEqual(protocol.spool_stem(123, "Fri Dec 18 21:00:00 2026"), "123-20261218T210000")
        self.assertEqual(protocol.spool_stem(123, "Sat Dec  5 01:02:03 2026"), "123-20261205T010203")

    def test_an_unparseable_start_time_is_still_a_safe_name(self):
        self.assertEqual(protocol.spool_stem(7, "../x y:z"), "7-x-y-z")

    def test_lost_count_ignores_damaged_lines(self):
        tmp = Path(tempfile.mkdtemp(prefix="duet-"))
        self.addCleanup(shutil.rmtree, str(tmp), True)
        path = tmp / "a.lost"
        self.assertEqual(protocol.lost_count(path), 0)
        path.write_bytes(b"2\nbroken\n5\n\n")
        self.assertEqual(protocol.lost_count(path), 7)


if __name__ == "__main__":
    unittest.main()
