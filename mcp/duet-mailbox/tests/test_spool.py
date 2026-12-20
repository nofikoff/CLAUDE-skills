"""Spool intake (data-model.md §Spool, FR-013): events the hook kept while the mailbox was down."""
import asyncio
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from duet_mailbox import PROTOCOL_VERSION, config, protocol  # noqa: E402
from duet_mailbox.intake import Observer  # noqa: E402
from duet_mailbox.spool import SpoolIntake  # noqa: E402
from duet_mailbox.store import Store, StoreWriteError  # noqa: E402

PID = 4242
START = "Fri Dec 18 21:00:00 2026"
STEM = protocol.spool_stem(PID, START)


def at(minute: int) -> str:
    return f"2026-12-18T21:{minute:02d}:00.000+00:00"


def line(event, minute, text=None, *, uid="new", pid=PID, **extra):
    request = {"op": "observe", "v": PROTOCOL_VERSION, "uid": uuid.uuid4().hex if uid == "new" else uid,
               "pid": pid, "proc_start": START, "session_id": "conv-1", "cwd": "/Users/x/proj", "at": at(minute),
               "cc_version": "2.1.352", "account": None, "event": event, "title": None, "text": text, "detail": {}}
    request.update(extra)
    return request


class Plain:
    """Redaction is tested in test_redact and test_intake; here it only has to pass the text through."""

    async def redact(self, text):
        return text


class SpoolCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="duet-spool-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.layout = config.ensure_state_dir(self.tmp / "s")
        self.store = Store.open(self.layout.db)
        self.addCleanup(self.store.close)
        self.observer = Observer(self.store, Plain())
        self.calls = 0
        self.before_call = None  # a test's hook into the middle of a pass
        self.spool = SpoolIntake(self.layout.spool, self.observe, self.store)

    async def observe(self, request):
        self.calls += 1
        if self.before_call is not None:
            self.before_call(self.calls)
        return await self.observer(request)

    def write(self, suffix, *requests, raw=b""):
        path = self.layout.spool / (STEM + suffix)
        with open(str(path), "ab") as handle:
            for request in requests:
                handle.write(json.dumps(request, ensure_ascii=False).encode("utf-8") + b"\n")
            handle.write(raw)
        return path

    def rows(self, sql, args=()):
        conn = sqlite3.connect(str(self.layout.db))
        try:
            return conn.execute(sql, args).fetchall()
        finally:
            conn.close()

    def journal(self):
        return self.rows("SELECT kind, text, at FROM events ORDER BY id")

    def files(self):
        return sorted(path.name for path in self.layout.spool.iterdir())


class OrderTest(SpoolCase):
    async def test_the_rotated_half_goes_first_and_accepted_files_are_removed(self):
        self.write(".jsonl", line("Stop", 3, "ответ"))
        self.write(".1", line("UserPromptSubmit", 1, "старый запрос"), line("Stop", 2, "старый ответ"))
        self.assertEqual(await self.spool.take(), 3)
        self.assertEqual([row[:2] for row in self.journal()],
                         [("prompt", "старый запрос"), ("result", "старый ответ"), ("result", "ответ")])
        self.assertEqual(self.files(), [])

    async def test_events_keep_the_time_of_the_hook(self):
        self.write(".jsonl", line("UserPromptSubmit", 7, "из spool"))
        await self.spool.take()
        self.assertEqual(self.journal(), [("prompt", "из spool", at(7))])
        self.assertEqual(self.rows("SELECT state, state_since FROM sessions"), [("working", at(7))])

    async def test_files_of_several_sessions_are_all_taken(self):
        other = protocol.spool_stem(5151, START)
        self.write(".jsonl", line("UserPromptSubmit", 1, "первая"))
        with open(str(self.layout.spool / (other + ".jsonl")), "wb") as handle:
            handle.write(json.dumps(line("UserPromptSubmit", 1, "вторая", pid=5151)).encode() + b"\n")
        self.assertEqual(await self.spool.take(), 2)
        self.assertEqual(self.rows("SELECT count(*) FROM sessions"), [(2,)])

    async def test_an_empty_or_missing_spool_is_a_quiet_pass(self):
        self.assertEqual(await self.spool.take(), 0)
        shutil.rmtree(str(self.layout.spool))
        self.assertEqual(await self.spool.take(), 0)


class TakingTest(SpoolCase):
    async def test_lines_the_hook_appends_during_the_pass_wait_for_the_next(self):
        self.write(".jsonl", line("UserPromptSubmit", 1, "до прохода"))

        def hook_appends(call):
            if call == 1:  # the file is already renamed: the hook's O_CREAT makes a new one
                self.write(".jsonl", line("Stop", 2, "во время прохода"))

        self.before_call = hook_appends
        self.assertEqual(await self.spool.take(), 1)
        self.assertEqual(self.files(), [STEM + ".jsonl"])
        self.before_call = None
        self.assertEqual(await self.spool.take(), 1)
        self.assertEqual([row[1] for row in self.journal()], ["до прохода", "во время прохода"])

    async def test_a_file_left_by_an_interrupted_pass_is_taken_first(self):
        left = self.layout.spool / (STEM + ".jsonl.taking-20261218T210000000000")
        left.write_bytes(json.dumps(line("UserPromptSubmit", 1, "прерванный проход")).encode() + b"\n")
        self.write(".jsonl", line("Stop", 2, "после"))
        self.assertEqual(await self.spool.take(), 2)
        self.assertEqual([row[1] for row in self.journal()], ["прерванный проход", "после"])
        self.assertEqual(self.files(), [])

    async def test_a_write_error_keeps_the_file_for_the_next_pass(self):
        self.write(".jsonl", line("UserPromptSubmit", 1, "первое"), line("Stop", 2, "второе"))

        def disk_full(call):
            if call == 2:
                raise StoreWriteError("database or disk is full")

        self.before_call = disk_full
        with self.assertLogs("duet_mailbox.spool", level="WARNING"):
            await self.spool.take()
        self.assertEqual(len(self.files()), 1)
        self.assertIn(".taking-", self.files()[0])
        self.before_call = None
        await self.spool.take()
        self.assertEqual([row[1] for row in self.journal()], ["первое", "второе"])  # the uid kept "первое" single
        self.assertEqual(self.files(), [])


class ContentTest(SpoolCase):
    async def test_a_spooled_stop_is_a_result_and_never_claims_the_queue(self):
        await self.observer(line("UserPromptSubmit", 1, "запрос"))
        [(session,)] = self.rows("SELECT id FROM sessions")
        self.store.enqueue(name=self.rows("SELECT name FROM sessions")[0][0], text="ждёт", at=at(1), since=at(0),
                           limit=30)
        self.write(".jsonl", line("Stop", 2, "ответ из deliver"))
        await self.spool.take()
        self.assertEqual(self.journal()[-1][:2], ("result", "ответ из deliver"))
        self.assertEqual(self.rows("SELECT session, status FROM messages"), [(session, "queued")])

    async def test_a_uid_already_taken_through_the_socket_adds_nothing(self):
        uid = uuid.uuid4().hex
        await self.observer(line("UserPromptSubmit", 1, "запрос", uid=uid))
        self.write(".jsonl", line("UserPromptSubmit", 1, "запрос", uid=uid))
        await self.spool.take()
        self.assertEqual(len(self.journal()), 1)

    async def test_lost_lines_become_one_notice_of_their_session(self):
        self.write(".jsonl", line("UserPromptSubmit", 1, "запрос"))
        self.write(".lost", raw=b"3\n4\n")
        await self.spool.take()
        [(session, text)] = self.rows("SELECT session, text FROM events WHERE kind = 'notice'")
        self.assertIn("потеряно 7 событий", text)
        self.assertEqual(session, self.rows("SELECT id FROM sessions")[0][0])
        self.assertEqual(self.files(), [])

    async def test_lost_lines_of_an_unknown_session_are_a_notice_of_the_mailbox(self):
        self.write(".lost", raw=b"1\n")
        await self.spool.take()
        self.assertEqual(self.rows("SELECT session FROM events WHERE kind = 'notice'"), [(None,)])
        self.assertIn("потеряно 1 событие", self.journal()[0][1])

    async def test_a_malformed_line_is_skipped_with_a_notice_and_the_rest_taken(self):
        self.write(".jsonl", line("UserPromptSubmit", 1, "первое"), raw=b"{broken\n")
        self.write(".jsonl", line("UserPromptSubmit", 2, "чужая версия", v=PROTOCOL_VERSION + 1),
                   line("UserPromptSubmit", 3, "не тот pid", pid="x"), ["не объект"],
                   line("Stop", 4, "последнее"))
        self.assertEqual(await self.spool.take(), 2)
        texts = [row[1] for row in self.journal()]
        self.assertEqual(texts[:2], ["первое", "последнее"])
        [notice] = texts[2:]
        self.assertIn("не разобрано отложенных событий: 4", notice)
        self.assertNotIn("чужая версия", notice)  # a line that failed is never quoted: it may hold a secret
        self.assertEqual(self.files(), [])

    async def test_a_line_cut_by_a_crash_counts_as_malformed(self):
        self.write(".jsonl", line("UserPromptSubmit", 1, "целое"), raw=b'{"op": "observe", "v": 1, "pid"')
        self.assertEqual(await self.spool.take(), 1)
        self.assertIn("не разобрано отложенных событий: 1", self.journal()[-1][1])


class FailingLineTest(SpoolCase):
    """An observer that raises on one line (a bug of the mailbox, not of the line) must not hold its session."""

    def raising_on(self, secret_text):
        async def observe(request):
            if request["text"] == secret_text:
                raise RuntimeError(f"cannot take {secret_text}")
            return await self.observer(request)

        self.spool.observe = observe

    async def test_the_line_is_counted_as_malformed_and_the_rest_is_taken(self):
        self.write(".jsonl", line("UserPromptSubmit", 1, "первое"), line("Stop", 2, "ломает наблюдателя"),
                   line("UserPromptSubmit", 3, "третье"))
        self.raising_on("ломает наблюдателя")
        with self.assertLogs("duet_mailbox.spool", level="WARNING") as logged:
            self.assertEqual(await self.spool.take(), 2)
        texts = [row[1] for row in self.journal()]
        self.assertEqual(texts[:2], ["первое", "третье"])
        self.assertIn("не разобрано отложенных событий: 1", texts[2])
        self.assertNotIn("ломает наблюдателя", texts[2])
        self.assertIn("RuntimeError", logged.output[0])
        self.assertNotIn("ломает наблюдателя", logged.output[0])  # the class only: a message may quote the line
        self.assertEqual(self.files(), [])

    async def test_later_files_of_the_session_are_not_held_back(self):
        self.write(".1", line("UserPromptSubmit", 1, "старое"), line("Stop", 2, "ломает наблюдателя"))
        self.write(".jsonl", line("UserPromptSubmit", 3, "новое"))
        self.raising_on("ломает наблюдателя")
        with self.assertLogs("duet_mailbox.spool", level="WARNING"):
            self.assertEqual(await self.spool.take(), 2)
        texts = [row[1] for row in self.journal()]
        self.assertEqual(texts[0], "старое")
        self.assertEqual(texts[-1], "новое")
        self.assertEqual(self.files(), [])

    async def test_a_write_error_still_keeps_the_whole_file(self):
        self.write(".jsonl", line("UserPromptSubmit", 1, "первое"), line("Stop", 2, "второе"))

        async def disk_full(request):
            if request["text"] == "второе":
                raise StoreWriteError("database or disk is full")
            return await self.observer(request)

        self.spool.observe = disk_full
        with self.assertLogs("duet_mailbox.spool", level="WARNING"):
            await self.spool.take()
        self.assertEqual(len(self.files()), 1)
        self.assertIn(".taking-", self.files()[0])


if __name__ == "__main__":
    unittest.main()
