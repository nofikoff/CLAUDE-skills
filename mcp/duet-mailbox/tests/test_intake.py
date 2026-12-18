"""Hook socket of the Duet mailbox (tasks.md T007, contracts/hook-socket.md): framing, versions, errors.

`observe` (T012) runs against a real store and the real gitleaks; `deliver` and `wait` join with T024, T025.
"""
import asyncio
import json
import os
import secrets
import shutil
import socket
import sqlite3
import stat
import string
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from duet_mailbox import PROTOCOL_VERSION  # noqa: E402
from duet_mailbox.intake import Intake, IntakeError, Observer  # noqa: E402
from duet_mailbox.protocol import utc_now  # noqa: E402
from duet_mailbox.redact import NOT_RECORDED, Redactor  # noqa: E402
from duet_mailbox.store import Store, StoreWriteError  # noqa: E402

REPO = Path(__file__).resolve().parents[3]
GITLEAKS = shutil.which("gitleaks") or "/opt/homebrew/bin/gitleaks"
START = "Fri Dec 18 21:00:00 2026"


def short_tmp() -> Path:
    # A unix socket path is limited to 104 bytes on macOS; $TMPDIR alone can take half of that.
    return Path(tempfile.mkdtemp(prefix="duet-", dir="/tmp"))


class IntakeCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = short_tmp()
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.sock = self.tmp / "hook.sock"
        self.seen = []
        self.intake = Intake(self.sock)

        async def observe(request):
            self.seen.append(request)
            return {"ok": True}

        self.intake.register("observe", observe)

    async def asyncTearDown(self):
        await self.intake.close()

    async def ask(self, payload, raw: bytes = None):
        reader, writer = await asyncio.open_unix_connection(str(self.sock))
        try:
            writer.write(raw if raw is not None else json.dumps(payload, ensure_ascii=False).encode() + b"\n")
            await writer.drain()
            line = await asyncio.wait_for(reader.readline(), 5)
            return json.loads(line) if line else None
        finally:
            writer.close()
            await writer.wait_closed()


class FramingTest(IntakeCase):
    async def test_a_registered_op_gets_its_handler_answer(self):
        await self.intake.start()
        answer = await self.ask({"op": "observe", "v": PROTOCOL_VERSION, "event": "Stop", "text": "ответ"})
        self.assertEqual(answer, {"ok": True})
        self.assertEqual(self.seen[0]["text"], "ответ")

    async def test_unsupported_versions(self):
        await self.intake.start()
        for version in (PROTOCOL_VERSION + 1, 0, None, "1", True):
            payload = {"op": "observe"}
            if version is not None:
                payload["v"] = version
            self.assertEqual(await self.ask(payload), {"error": "unsupported_version"}, version)
        self.assertEqual(self.seen, [])

    async def test_unknown_op(self):
        await self.intake.start()
        self.assertEqual(await self.ask({"op": "teleport", "v": PROTOCOL_VERSION}), {"error": "unknown_op"})

    async def test_malformed_requests(self):
        await self.intake.start()
        self.assertEqual(await self.ask(None, raw=b"{not json\n"), {"error": "bad_request"})
        self.assertEqual(await self.ask(None, raw=b"[1, 2]\n"), {"error": "bad_request"})
        self.assertEqual(await self.ask(None, raw=b'{"op": "observe", "v": 1, "t": "\xff\xfe"}\n'),
                         {"error": "bad_request"})

    async def test_a_large_request_line_is_read_whole(self):
        await self.intake.start()
        text = "ж" * 200_000
        self.assertEqual(await self.ask({"op": "observe", "v": PROTOCOL_VERSION, "text": text}), {"ok": True})
        self.assertEqual(self.seen[0]["text"], text)

    async def test_store_write_error_becomes_write_failed(self):
        async def failing(request):
            raise StoreWriteError("database or disk is full")

        self.intake.register("deliver", failing)
        await self.intake.start()
        self.assertEqual(await self.ask({"op": "deliver", "v": PROTOCOL_VERSION}), {"error": "write_failed"})

    async def test_a_crashing_handler_does_not_stop_the_server(self):
        async def broken(request):
            raise RuntimeError("bug")

        self.intake.register("deliver", broken)
        await self.intake.start()
        with self.assertLogs("duet_mailbox.intake", level="ERROR"):
            self.assertEqual(await self.ask({"op": "deliver", "v": PROTOCOL_VERSION}), {"error": "internal"})
        self.assertEqual(await self.ask({"op": "observe", "v": PROTOCOL_VERSION}), {"ok": True})

    async def test_a_slow_connection_does_not_hold_another(self):
        release = asyncio.Event()

        async def slow(request):
            await release.wait()
            return {"messages": []}

        self.intake.register("wait", slow)
        await self.intake.start()
        waiting = asyncio.create_task(self.ask({"op": "wait", "v": PROTOCOL_VERSION}))
        await asyncio.sleep(0.05)
        self.assertEqual(await asyncio.wait_for(self.ask({"op": "observe", "v": PROTOCOL_VERSION}), 5),
                         {"ok": True})  # the held `wait` would never answer: any bound short of forever works
        release.set()
        self.assertEqual(await waiting, {"messages": []})

    def test_an_op_registers_once(self):
        with self.assertRaises(ValueError):
            self.intake.register("observe", lambda request: None)


class SocketFileTest(IntakeCase):
    async def test_socket_is_owner_only_under_a_loose_umask(self):
        old = os.umask(0o022)
        try:
            await self.intake.start()
            self.assertEqual(os.umask(0o022), 0o022, "the bind umask leaked into the process")
        finally:
            os.umask(old)
        self.assertTrue(stat.S_ISSOCK(self.sock.stat().st_mode))
        self.assertEqual(stat.S_IMODE(self.sock.stat().st_mode), 0o600)

    async def test_a_stale_socket_file_is_replaced(self):
        stale = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        stale.bind(str(self.sock))
        stale.close()  # the file stays, nobody listens
        await self.intake.start()
        self.assertEqual(await self.ask({"op": "observe", "v": PROTOCOL_VERSION}), {"ok": True})

    async def test_a_regular_file_on_the_path_is_replaced(self):
        self.sock.write_text("left over")
        await self.intake.start()
        self.assertEqual(await self.ask({"op": "observe", "v": PROTOCOL_VERSION}), {"ok": True})

    async def test_a_live_mailbox_on_the_path_is_not_taken_over(self):
        await self.intake.start()
        second = Intake(self.sock)
        with self.assertRaises(IntakeError):
            await second.start()
        self.assertEqual(await self.ask({"op": "observe", "v": PROTOCOL_VERSION}), {"ok": True})

    async def test_close_ends_held_connections_and_removes_the_socket(self):
        async def forever(request):
            await asyncio.Event().wait()

        self.intake.register("wait", forever)
        await self.intake.start()
        reader, writer = await asyncio.open_unix_connection(str(self.sock))
        writer.write(json.dumps({"op": "wait", "v": PROTOCOL_VERSION}).encode() + b"\n")
        await writer.drain()
        await asyncio.sleep(0.05)
        await asyncio.wait_for(self.intake.close(), 2)
        self.assertEqual(await asyncio.wait_for(reader.read(), 2), b"")
        writer.close()
        self.assertFalse(os.path.lexists(self.sock))


def at(minute: int, second: int = 0) -> str:
    return f"2026-12-18T21:{minute:02d}:{second:02d}.000+00:00"


class ObserveCase(unittest.IsolatedAsyncioTestCase):
    """The observe handler behind a real socket, with the journal in a temporary database."""

    gitleaks = GITLEAKS

    async def asyncSetUp(self):
        self.tmp = short_tmp()
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.store = Store.open(self.tmp / "mailbox.db")
        self.addCleanup(self.store.close)
        top = self.tmp / "top"  # no local secrets files: gitleaks rules alone
        top.mkdir()
        self.redactor = Redactor(self.gitleaks, config=REPO / ".gitleaks.toml", secrets_top=top)
        self.cancelled = []
        self.intake = Intake(self.tmp / "hook.sock")
        self.intake.register("observe", Observer(self.store, self.redactor, cancel=self.cancelled.append))
        await self.intake.start()

    async def asyncTearDown(self):
        await self.intake.close()

    async def observe(self, event, *, pid=4242, when=None, text=None, detail=None, uid="new", session_id="conv-1",
                      fields=None, **extra):
        request = {"op": "observe", "v": PROTOCOL_VERSION, "pid": pid, "proc_start": START,
                   "session_id": session_id, "cwd": "/Users/x/proj", "at": when or utc_now(),
                   "cc_version": "2.1.352", "account": None, "event": event, "title": None, "text": text,
                   "detail": detail or {}, "uid": uuid.uuid4().hex if uid == "new" else uid}
        request.update(extra)
        request.update(fields or {})
        reader, writer = await asyncio.open_unix_connection(str(self.tmp / "hook.sock"))
        try:
            writer.write(json.dumps(request, ensure_ascii=False).encode("utf-8") + b"\n")
            await writer.drain()
            return json.loads(await asyncio.wait_for(reader.readline(), 10))
        finally:
            writer.close()
            await writer.wait_closed()

    def rows(self, sql, args=()):
        conn = sqlite3.connect(str(self.tmp / "mailbox.db"))
        try:
            return conn.execute(sql, args).fetchall()
        finally:
            conn.close()

    def session(self, pid=4242):
        rows = self.rows("SELECT id, name, state, state_since, last_activity, awaiting_reply FROM sessions "
                         "WHERE pid = ?", (pid,))
        return rows[0] if rows else None

    def events(self):
        return self.rows("SELECT kind, text, at, conversation FROM events ORDER BY id")


class ObserveTest(ObserveCase):
    async def test_session_start_creates_an_idle_session_and_its_conversation(self):
        self.assertEqual(await self.observe("SessionStart", when=at(1), detail={"source": "startup"}), {"ok": True})
        _, name, state, since, _, _ = self.session()
        self.assertEqual((state, since), ("idle", at(1)))
        self.assertTrue(name.startswith("proj-"))
        self.assertEqual(self.rows("SELECT session_id, started_at, source, ended_at FROM conversations"),
                         [("conv-1", at(1), "startup", None)])
        self.assertEqual(self.events(), [])

    async def test_prompt_is_journalled_and_starts_the_turn(self):
        await self.observe("SessionStart", when=at(1))
        await self.observe("UserPromptSubmit", when=at(2), text="почини импорт")
        self.assertEqual(self.events(), [("prompt", "почини импорт", at(2), "conv-1")])
        self.assertEqual(self.session()[2:5], ("working", at(2), at(2)))

    async def test_stop_records_the_result_and_ends_the_turn(self):
        await self.observe("UserPromptSubmit", when=at(2), text="вопрос")
        await self.observe("Stop", when=at(3), text="ответ")
        self.assertEqual([row[:2] for row in self.events()], [("prompt", "вопрос"), ("result", "ответ")])
        self.assertEqual(self.session()[2], "idle")

    async def test_failure_and_interrupt_end_the_turn(self):
        for minute, event in ((3, "StopFailure"), (5, "Interrupt")):
            await self.observe("UserPromptSubmit", when=at(minute - 1), text="ход")
            await self.observe(event, when=at(minute))
            self.assertEqual(self.session()[2], "idle", event)
        kinds = [row[0] for row in self.events()]
        self.assertEqual(kinds, ["prompt", "notice", "prompt"])  # a failed turn leaves a notice, Esc does not

    async def test_notifications_move_to_waiting_states_and_leave_a_notice(self):
        cases = (("permission_prompt", "waiting_permission"), ("elicitation_dialog", "waiting_input"),
                 ("agent_needs_input", "waiting_input"))
        for minute, (kind, state) in enumerate(cases, start=1):
            await self.observe("UserPromptSubmit", when=at(minute * 2), text="ход")
            await self.observe("Notification", when=at(minute * 2 + 1), text="нужно решение",
                               detail={"notification_type": kind})
            self.assertEqual(self.session()[2], state, kind)
        notices = [text for kind, text, _, _ in self.events() if kind == "notice"]
        self.assertEqual(len(notices), 3)
        self.assertTrue(all("нужно решение" in text for text in notices))

    async def test_an_idle_notification_changes_nothing_and_leaves_no_row(self):
        await self.observe("SessionStart", when=at(1))
        await self.observe("Notification", when=at(2), text="жду", detail={"notification_type": "idle_prompt"})
        self.assertEqual(self.session()[2], "idle")
        self.assertEqual(self.events(), [])

    async def test_clear_and_resume_close_the_conversation_and_keep_the_session(self):
        for reason in ("clear", "resume"):
            with self.subTest(reason=reason):
                conv = f"conv-{reason}"
                await self.observe("SessionStart", when=at(1), session_id=conv)
                before = self.session()
                await self.observe("SessionEnd", when=at(2), session_id=conv, detail={"reason": reason})
                await self.observe("SessionStart", when=at(3), session_id=conv + "-next", detail={"source": reason})
                after = self.session()
                self.assertEqual((after[0], after[1], after[2]), (before[0], before[1], "idle"))
                self.assertEqual(self.rows("SELECT ended_at FROM conversations WHERE session_id = ?", (conv,)),
                                 [(at(2),)])
                self.assertEqual(self.rows("SELECT ended_at FROM conversations WHERE session_id = ?",
                                           (conv + "-next",)), [(None,)])

    async def test_another_end_reason_ends_the_session(self):
        await self.observe("SessionStart", when=at(1))
        await self.observe("SessionEnd", when=at(2), detail={"reason": "logout"})
        self.assertEqual(self.session()[2], "ended")
        self.assertEqual(self.rows("SELECT ended_at, end_reason FROM sessions"), [(at(2), "logout")])

    async def test_unknown_event_is_kept_as_a_format_notice_with_the_version(self):
        await self.observe("Teleport", when=at(1), text="новое поле")
        [(kind, text, when, _)] = self.events()
        self.assertEqual((kind, when), ("notice", at(1)))
        self.assertIn("формат изменился", text)
        self.assertIn("Teleport", text)
        self.assertIn("2.1.352", text)
        self.assertIn("новое поле", text)

    async def test_an_event_without_session_start_creates_the_session(self):
        await self.observe("UserPromptSubmit", when=at(4), text="сразу запрос")
        self.assertEqual(self.session()[2], "working")
        self.assertEqual(self.rows("SELECT session_id, started_at, source FROM conversations"),
                         [("conv-1", at(4), None)])

    async def test_time_is_the_hooks_not_the_time_of_arrival(self):
        await self.observe("UserPromptSubmit", when="2026-12-01T08:00:00.000+00:00", text="из spool")
        self.assertEqual(self.events()[0][2], "2026-12-01T08:00:00.000+00:00")
        self.assertEqual(self.session()[3:5], ("2026-12-01T08:00:00.000+00:00", "2026-12-01T08:00:00.000+00:00"))

    async def test_another_offset_is_stored_in_utc(self):
        await self.observe("UserPromptSubmit", when="2026-12-18T23:00:00+02:00", text="x")
        self.assertEqual(self.events()[0][2], at(0))

    async def test_an_older_event_does_not_move_the_state_back(self):
        await self.observe("UserPromptSubmit", when=at(2), text="запрос")
        await self.observe("Stop", when=at(5), text="ответ")
        await self.observe("UserPromptSubmit", when=at(3), text="запоздавший из spool")
        self.assertEqual(self.session()[2:4], ("idle", at(5)))
        self.assertEqual(len(self.events()), 3)  # the late prompt still joins the journal

    async def test_prompt_clears_the_pending_reply_link(self):
        await self.observe("SessionStart", when=at(1))
        session = self.session()[0]
        conn = sqlite3.connect(str(self.tmp / "mailbox.db"))
        conn.execute("INSERT INTO messages (session, text, created_at, status) VALUES (?, 'сообщение', ?, "
                     "'delivered')", (session, at(1)))
        conn.execute("UPDATE sessions SET awaiting_reply = (SELECT max(id) FROM messages)")
        conn.commit()
        conn.close()
        await self.observe("UserPromptSubmit", when=at(2), text="ход автора")
        self.assertIsNone(self.session()[5])

    async def test_prompt_and_end_cancel_the_waiter_of_the_session(self):
        await self.observe("SessionStart", when=at(1))
        session = self.session()[0]
        await self.observe("Stop", when=at(2), text="ответ")
        self.assertEqual(self.cancelled, [])
        await self.observe("UserPromptSubmit", when=at(3), text="ход")
        await self.observe("SessionEnd", when=at(4), detail={"reason": "clear"})
        self.assertEqual(self.cancelled, [session, session])

    async def test_title_is_kept_and_follows_renames(self):
        await self.observe("SessionStart", when=at(1), title=None)
        await self.observe("UserPromptSubmit", when=at(2), text="x", title="Импорт заказов")
        await self.observe("Stop", when=at(3), text="y", title=None)
        self.assertEqual(self.rows("SELECT title FROM sessions"), [("Импорт заказов",)])
        await self.observe("UserPromptSubmit", when=at(4), text="x", title="Импорт и выгрузка")
        self.assertEqual(self.rows("SELECT title FROM sessions"), [("Импорт и выгрузка",)])

    async def test_a_malformed_request_is_refused(self):
        for broken in ({"pid": "x"}, {"pid": None}, {"proc_start": None}, {"event": None}, {"at": "вчера"},
                       {"cwd": 5}, {"detail": "x"}, {"text": 5}, {"uid": 7}):
            with self.subTest(broken=broken):
                self.assertEqual(await self.observe("UserPromptSubmit", text="x", fields=broken),
                                 {"error": "bad_request"})
        self.assertEqual(self.rows("SELECT count(*) FROM sessions"), [(0,)])


class RepeatTest(ObserveCase):
    async def test_the_same_uid_from_the_socket_and_then_the_spool_is_one_event(self):
        uid = uuid.uuid4().hex
        await self.observe("UserPromptSubmit", when=at(2), text="запрос", uid=uid)
        await self.observe("Stop", when=at(3), text="ответ")
        self.assertEqual(await self.observe("UserPromptSubmit", when=at(2), text="запрос", uid=uid), {"ok": True})
        self.assertEqual([row[0] for row in self.events()], ["prompt", "result"])
        self.assertEqual(self.session()[2], "idle")

    async def test_concurrent_copies_of_one_event_write_one_row(self):
        uid = uuid.uuid4().hex
        answers = await asyncio.gather(*(self.observe("UserPromptSubmit", when=at(2), text="запрос", uid=uid)
                                         for _ in range(4)))
        self.assertEqual(answers, [{"ok": True}] * 4)
        self.assertEqual(len(self.events()), 1)

    async def test_events_without_uid_are_all_kept(self):
        await self.observe("UserPromptSubmit", when=at(2), text="a", uid=None)
        await self.observe("UserPromptSubmit", when=at(2), text="a", uid=None)
        self.assertEqual(len(self.events()), 2)


class RedactionTest(ObserveCase):
    async def test_a_secret_in_the_prompt_never_reaches_the_journal(self):
        token = "ghp_" + "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(36))
        await self.observe("UserPromptSubmit", text=f"ключ {token} в запросе")
        self.assertEqual(self.events()[0][1], "ключ [секрет вырезан: github-pat] в запросе")

    async def test_the_title_is_redacted_too(self):
        token = "ghp_" + "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(36))
        await self.observe("UserPromptSubmit", text="x", title=f"сессия {token}")
        self.assertNotIn(token, self.rows("SELECT title FROM sessions")[0][0])


class BrokenRedactionTest(ObserveCase):
    gitleaks = "/nonexistent/gitleaks"

    async def test_without_gitleaks_the_event_is_kept_without_its_text(self):
        with self.assertLogs("duet_mailbox.intake", level="WARNING"):
            await self.observe("UserPromptSubmit", when=at(2), text="ключ, которого не видно")
        self.assertEqual(self.events()[0][:2], ("prompt", NOT_RECORDED))
        self.assertEqual(self.session()[2], "working")

    async def test_an_event_without_text_needs_no_gitleaks(self):
        await self.observe("SessionStart", when=at(1))
        self.assertEqual(self.session()[2], "idle")


class LoadTest(ObserveCase):
    async def test_twelve_sessions_at_once_are_each_answered_within_the_hook_budget(self):
        # Best of three rounds: one round on a Mac at load average 12 missed by 45 ms (measured 2026-12-18, a
        # typical round takes 70 ms). Redaction run one after another costs 12 x 25 ms in every round.
        await self.observe("UserPromptSubmit", pid=1, text="прогрев gitleaks")  # first exec reads the binary

        async def timed(pid):
            started = time.monotonic()
            answer = await self.observe("UserPromptSubmit", pid=pid, text=f"запрос сессии {pid} " * 40)
            return answer, time.monotonic() - started

        rounds = []
        for base in (100, 200, 300):
            results = await asyncio.gather(*(timed(base + n) for n in range(12)))
            self.assertEqual([answer for answer, _ in results], [{"ok": True}] * 12)
            rounds.append(max(elapsed for _, elapsed in results))
        self.assertLessEqual(min(rounds), 0.3, "slowest answer per round: " + ", ".join(f"{r:.3f}" for r in rounds))
        self.assertEqual(self.rows("SELECT count(DISTINCT session) FROM events"), [(37,)])


if __name__ == "__main__":
    unittest.main()
