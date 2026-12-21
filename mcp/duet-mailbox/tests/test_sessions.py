"""Session identity, names, states and liveness (data-model.md §sessions, §State transitions)."""
import asyncio
import dataclasses
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from duet_mailbox import protocol, sessions  # noqa: E402
from duet_mailbox.intake import HookEvent, Observer  # noqa: E402
from duet_mailbox.redact import Redactor  # noqa: E402
from duet_mailbox.store import SessionRow, Store  # noqa: E402

AT = "2026-12-18T21:00:00.000+00:00"
LATER = "2026-12-18T21:05:00.000+00:00"
START = "Fri Dec 18 21:00:00 2026"


def dead_pid() -> int:
    child = subprocess.Popen(["/usr/bin/true"])
    child.wait()
    return child.pid


class SessionCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="duet-sessions-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.store = Store.open(self.tmp / "mailbox.db")
        self.addCleanup(self.store.close)

    def ensure(self, pid=101, proc_start=START, cwd="/Users/x/proj", **kwargs):
        return sessions.ensure_session(self.store, pid=pid, proc_start=proc_start, cwd=cwd, at=AT, **kwargs)

    def row(self, session: int) -> SessionRow:
        columns = ", ".join(field.name for field in dataclasses.fields(SessionRow))
        with self.store.reading() as conn:
            return SessionRow(*conn.execute(f"SELECT {columns} FROM sessions WHERE id = ?", (session,)).fetchone())

    def record(self, event, at, detail=None, pid=101, proc_start=START):
        """One hook event through the path the `observe` handler runs; no text, so the filter is never asked."""
        observer = Observer(self.store, Redactor(None, config=self.tmp / "gitleaks.toml", secrets_top=None))
        asyncio.run(observer.record(HookEvent(
            pid=pid, proc_start=proc_start, event=event, cwd="/Users/x/proj", at=at, uid=None, conversation=None,
            cc_version=None, title=None, text=None, detail=detail or {})))


class NameTest(SessionCase):
    def test_name_is_cwd_basename_and_three_hex_of_the_process_identity(self):
        session, created = self.ensure()
        digest = hashlib.sha1(f"101:{START}".encode()).hexdigest()
        self.assertTrue(created)
        self.assertEqual(session.name, f"proj-{digest[:3]}")

    def test_a_taken_name_moves_to_the_next_three_hex(self):
        digest = hashlib.sha1(f"102:{START}".encode()).hexdigest()
        candidates = list(sessions.name_candidates("/a/proj", 102, START))
        self.assertEqual(candidates[:2], [f"proj-{digest[0:3]}", f"proj-{digest[3:6]}"])
        self.store.ensure_session(pid=999, proc_start="other", cwd="/a/x", at=AT, names=[candidates[0]])
        session, _ = self.ensure(pid=102, cwd="/a/proj")
        self.assertEqual(session.name, candidates[1])

    def test_name_does_not_change_for_a_known_session(self):
        first, _ = self.ensure(cwd="/Users/x/proj")
        again, created = self.ensure(cwd="/Users/x/elsewhere")
        self.assertFalse(created)
        self.assertEqual((again.id, again.name), (first.id, first.name))

    def test_root_cwd_still_gives_a_name(self):
        session, _ = self.ensure(cwd="/")
        self.assertRegex(session.name, r"^session-[0-9a-f]{3}$")

    def test_trailing_slash_is_ignored(self):
        session, _ = self.ensure(cwd="/Users/x/proj/")
        self.assertTrue(session.name.startswith("proj-"))


class IdentityTest(SessionCase):
    def test_one_process_is_one_session(self):
        first, _ = self.ensure()
        second, created = self.ensure()
        self.assertFalse(created)
        self.assertEqual(first.id, second.id)

    def test_a_reused_pid_with_another_start_time_is_a_new_session(self):
        first, _ = self.ensure()
        second, created = self.ensure(proc_start="Sat Dec 19 08:00:00 2026")
        self.assertTrue(created)
        self.assertNotEqual(first.id, second.id)
        self.assertNotEqual(first.name, second.name)

    def test_concurrent_first_events_create_one_session(self):
        async def race():
            return await asyncio.gather(*(asyncio.to_thread(self.ensure) for _ in range(12)))

        results = asyncio.run(race())
        self.assertEqual({session.id for session, _ in results}, {results[0][0].id})
        self.assertEqual(sum(created for _, created in results), 1)

    def test_a_new_session_starts_idle_with_its_fields(self):
        session, _ = self.ensure(title="Импорт")
        self.assertEqual((session.state, session.state_since, session.last_activity), ("idle", AT, AT))
        self.assertEqual((session.title, session.cwd), ("Импорт", "/Users/x/proj"))


class TransitionTableTest(unittest.TestCase):
    def check(self, current, event, expected, detail=None):
        self.assertEqual(sessions.next_state(current, event, detail), expected, (current, event, detail))

    def test_session_start(self):
        for current in ("idle", "working", "waiting_permission", "waiting_input"):
            self.check(current, "SessionStart", None if current == "idle" else "idle")

    def test_turn_starts(self):
        self.check("idle", "UserPromptSubmit", "working")
        self.check("idle", sessions.DELIVERED, "working")
        self.check("working", "UserPromptSubmit", None)
        self.check("waiting_permission", "UserPromptSubmit", "working")
        self.check("waiting_input", "UserPromptSubmit", "working")

    def test_turn_ends(self):
        for event in ("Stop", "StopFailure", "Interrupt"):
            for current in ("working", "waiting_permission", "waiting_input"):
                self.check(current, event, "idle")
            self.check("idle", event, None)

    def test_notifications(self):
        self.check("working", "Notification", "waiting_permission", {"notification_type": "permission_prompt"})
        self.check("working", "Notification", "waiting_input", {"notification_type": "elicitation_dialog"})
        self.check("working", "Notification", "waiting_input", {"notification_type": "agent_needs_input"})
        self.check("waiting_input", "Notification", "waiting_permission", {"notification_type": "permission_prompt"})
        self.check("working", "Notification", None, {"notification_type": "idle_prompt"})
        self.check("idle", "Notification", None, {"notification_type": "permission_prompt"})

    def test_session_end(self):
        for reason in ("clear", "resume"):
            self.check("working", "SessionEnd", None, {"reason": reason})
        for current in ("idle", "working", "waiting_input"):
            self.check(current, "SessionEnd", "ended", {"reason": "logout"})
        self.check("idle", "SessionEnd", "ended")

    def test_terminal_states_never_change(self):
        for current in ("ended", "lost"):
            for event in ("SessionStart", "UserPromptSubmit", "Stop", "SessionEnd", sessions.DELIVERED):
                self.check(current, event, None)

    def test_unknown_event_changes_nothing(self):
        self.check("working", "SomethingNew", None)


class ObservedTransitionTest(SessionCase):
    """The transition table as `Observer.record` persists it (Store.observe)."""

    def test_state_change_is_persisted_with_its_time(self):
        session, _ = self.ensure()
        self.record("UserPromptSubmit", LATER)
        row = self.row(session.id)
        self.assertEqual((row.state, row.state_since, row.last_activity), ("working", LATER, LATER))

    def test_no_change_still_moves_last_activity_but_not_state_since(self):
        session, _ = self.ensure()
        self.record("Stop", LATER)
        row = self.row(session.id)
        self.assertEqual((row.state, row.state_since, row.last_activity), ("idle", AT, LATER))

    def test_an_older_event_does_not_move_last_activity_back(self):
        session, _ = self.ensure()
        self.record("UserPromptSubmit", LATER)
        self.record("Notification", AT, {"notification_type": "x"})
        self.assertEqual(self.row(session.id).last_activity, LATER)

    def test_end_records_time_and_reason(self):
        session, _ = self.ensure()
        self.record("SessionEnd", LATER, {"reason": "logout"})
        row = self.row(session.id)
        self.assertEqual((row.state, row.ended_at, row.end_reason), ("ended", LATER, "logout"))

    def test_clear_keeps_the_session_alive(self):
        session, _ = self.ensure()
        self.record("UserPromptSubmit", AT)
        self.record("SessionEnd", LATER, {"reason": "clear"})
        row = self.row(session.id)
        self.assertEqual((row.state, row.ended_at), ("working", None))


class LivenessTest(SessionCase):
    def test_proc_start_of_a_live_and_a_dead_process(self):
        start = protocol.proc_start(os.getpid())
        self.assertRegex(start, r"^[A-Z][a-z]{2} [A-Z][a-z]{2} +\d{1,2} \d\d:\d\d:\d\d \d{4}$")
        self.assertNotIn("  ", start)
        self.assertIsNone(protocol.proc_start(dead_pid()))

    def test_dead_process_and_reused_pid_are_lost_the_live_one_stays(self):
        me = os.getpid()
        live, _ = self.ensure(pid=me, proc_start=protocol.proc_start(me))
        dead, _ = self.ensure(pid=dead_pid())
        reused, _ = self.ensure(pid=me, proc_start="Mon Jan  1 00:00:00 2001")
        lost = sessions.check_liveness(self.store, at=LATER)
        self.assertEqual(sorted(lost), sorted([dead.id, reused.id]))
        self.assertEqual(self.row(live.id).state, "idle")
        for session in (dead, reused):
            row = self.row(session.id)
            self.assertEqual((row.state, row.state_since, row.ended_at), ("lost", LATER, LATER))

    def test_whitespace_in_the_stored_start_time_does_not_matter(self):
        me = os.getpid()
        padded = protocol.proc_start(me).replace(" ", "  ") + "  "
        session, _ = self.ensure(pid=me, proc_start=padded)
        self.assertEqual(sessions.check_liveness(self.store, at=LATER), [])
        self.assertEqual(self.row(session.id).state, "idle")

    def test_ended_sessions_are_not_checked(self):
        pid = dead_pid()
        session, _ = self.ensure(pid=pid)
        self.record("SessionEnd", AT, {"reason": "logout"}, pid=pid)
        self.assertEqual(sessions.check_liveness(self.store, at=LATER), [])
        self.assertEqual(self.row(session.id).state, "ended")

    def test_a_failing_ps_marks_nothing_lost(self):
        session, _ = self.ensure(pid=dead_pid())

        def broken(pid):
            raise protocol.ProcessCheckError("ps failed")

        with self.assertLogs("duet_mailbox.sessions", level="WARNING"):
            self.assertEqual(sessions.check_liveness(self.store, at=LATER, proc_start=broken), [])
        self.assertEqual(self.row(session.id).state, "idle")


class ScanTest(unittest.TestCase):
    """Live Claude Code processes found in memory, before any hook event of theirs (FR-033)."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="duet-scan-"))
        self.addCleanup(shutil.rmtree, str(self.dir), True)
        self.procs = {}  # pid -> (tty, start, args)
        self.cwds = {}

    def proc(self, pid, *, tty="ttys001", start=START, args="claude --dangerously-skip-permissions", cwd=None):
        self.procs[pid] = (tty, start, args)
        if cwd is not None:
            self.cwds[pid] = cwd

    def file(self, pid, **fields):
        body = {"pid": pid, "procStart": START, "kind": "interactive", "entrypoint": "cli",
                "cwd": "/Users/x/proj", "name": "Лендинг", "updatedAt": 1796389936897}
        body.update(fields)
        (self.dir / f"{pid}.json").write_text(json.dumps(body), encoding="utf-8")

    def scan(self):
        return sessions.scan_processes(
            self.dir, claude_pids=lambda: {pid: tty for pid, (tty, _, _) in self.procs.items()},
            proc_start=lambda pid: self.procs[pid][1], args_of=lambda pid: self.procs[pid][2],
            cwd_of=lambda pid: self.cwds.get(pid))

    def test_an_interactive_session_file_gives_cwd_title_and_last_update(self):
        self.proc(201)
        self.file(201)
        [found] = self.scan()
        self.assertEqual((found.pid, found.proc_start, found.cwd, found.title, found.updated_at),
                         (201, START, "/Users/x/proj", "Лендинг", "2026-12-04T13:12:16.897+00:00"))

    def test_a_headless_or_sdk_session_is_not_the_authors(self):
        for pid, fields in ((202, {"kind": "print"}), (203, {"entrypoint": "sdk-ts"})):
            self.proc(pid)
            self.file(pid, **fields)
        self.assertEqual(self.scan(), [])

    def test_without_a_file_the_process_itself_answers(self):
        self.proc(204, cwd="/Users/x/other")
        [found] = self.scan()
        self.assertEqual((found.cwd, found.title, found.updated_at), ("/Users/x/other", None, None))

    def test_a_file_of_an_earlier_process_on_the_same_pid_is_ignored(self):
        self.proc(205, cwd="/Users/x/now")
        self.file(205, procStart="Mon Jan  1 00:00:00 2001", cwd="/Users/x/then", kind="print")
        [found] = self.scan()
        self.assertEqual((found.cwd, found.title), ("/Users/x/now", None))

    def test_without_a_file_no_terminal_or_print_mode_is_not_the_authors(self):
        self.proc(206, tty="??", cwd="/a")
        self.proc(207, args="claude -p hello", cwd="/a")
        self.proc(208, args="claude --print --output-format json", cwd="/a")
        self.assertEqual(self.scan(), [])

    def test_a_process_gone_meanwhile_or_without_a_cwd_is_skipped(self):
        self.proc(209, start=None, cwd="/a")
        self.proc(210)
        self.assertEqual(self.scan(), [])

    def test_a_broken_file_falls_back_to_the_process(self):
        self.proc(211, cwd="/Users/x/proj")
        (self.dir / "211.json").write_text("{not json", encoding="utf-8")
        self.assertEqual([found.cwd for found in self.scan()], ["/Users/x/proj"])

    def test_the_real_ps_finds_no_claude_among_test_processes_without_failing(self):
        pids = sessions.claude_pids()
        self.assertNotIn(os.getpid(), pids)


class DiscoverTest(SessionCase):
    def running(self, pid=301, **fields):
        base = dict(pid=pid, proc_start=START, cwd="/Users/x/work-crm", title="work-crm-a0",
                    updated_at="2026-12-04T13:12:16.897+00:00")
        base.update(fields)
        return sessions.Running(**base)

    def test_an_unknown_live_session_is_created_idle_at_its_last_update(self):
        [created] = sessions.discover(self.store, [self.running()], at=LATER)
        row = self.row(created)
        self.assertEqual((row.state, row.cwd, row.title, row.last_activity),
                         ("idle", "/Users/x/work-crm", "work-crm-a0",
                          "2026-12-04T13:12:16.897+00:00"))
        self.assertTrue(row.name.startswith("work-crm-"))

    def test_without_an_update_time_now_is_used(self):
        [created] = sessions.discover(self.store, [self.running(updated_at=None)], at=LATER)
        self.assertEqual(self.row(created).last_activity, LATER)

    def test_a_known_session_is_left_as_it_is(self):
        known, _ = self.ensure(pid=301, cwd="/Users/x/reports")
        self.assertEqual(sessions.discover(self.store, [self.running()], at=LATER), [])
        self.assertEqual((self.row(known.id).name, self.row(known.id).cwd), (known.name, "/Users/x/reports"))


if __name__ == "__main__":
    unittest.main()
