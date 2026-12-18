"""Journal store of the Duet mailbox (tasks.md T003, data-model.md)."""
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from duet_mailbox import store as store_module  # noqa: E402
from duet_mailbox.protocol import MAX_TEXT_BYTES  # noqa: E402
from duet_mailbox.store import Store, StoreError, StoreWriteError  # noqa: E402

TABLES = {"sessions", "conversations", "events", "events_fts", "messages", "waiters", "access_log", "cursor",
          "meta"}


def add_session(path: Path, pid: int = 101, name: str = "proj-abc") -> int:
    conn = sqlite3.connect(str(path))
    try:
        cur = conn.execute(
            "INSERT INTO sessions (pid, proc_start, name, cwd, state, state_since, last_activity) "
            "VALUES (?, 'Fri Dec 18 21:00:00 2026', ?, '/tmp/proj', 'idle', '2026-12-18T21:00:00.000+00:00', "
            "'2026-12-18T21:00:00.000+00:00')", (pid, name))
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


class StoreCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="duet-store-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.path = self.tmp / "mailbox.db"

    def open(self, **kwargs) -> Store:
        store = Store.open(self.path, **kwargs)
        self.addCleanup(store.close)
        return store

    def raw(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path))
        self.addCleanup(conn.close)
        return conn


class SchemaTest(StoreCase):
    def test_empty_database_gets_the_whole_schema(self):
        store = self.open()
        names = {row[0] for row in self.raw().execute("SELECT name FROM sqlite_master WHERE type IN ('table')")}
        self.assertTrue(TABLES <= names, TABLES - names)
        self.assertEqual(store.schema_version(), 1)

    def test_columns_named_by_the_data_model(self):
        self.open()
        conn = self.raw()
        columns = {table: {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
                   for table in ("sessions", "messages", "events", "conversations")}
        self.assertIn("awaiting_reply", columns["sessions"])
        self.assertIn("reported_at", columns["messages"])
        self.assertTrue({"uid", "session", "conversation", "at", "kind", "text", "reply_to"} <= columns["events"])
        self.assertIn("ended_at", columns["conversations"])

    def test_an_event_uid_is_unique_and_may_be_absent(self):
        self.open()
        session = add_session(self.path)
        conn = self.raw()
        insert = "INSERT INTO events (uid, session, at, kind, text) VALUES (?, ?, 'x', 'prompt', 't')"
        conn.execute(insert, ("u-1", session))
        conn.execute(insert, (None, session))
        conn.execute(insert, (None, session))
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(insert, ("u-1", session))

    def test_journal_mode_is_wal(self):
        self.open()
        self.assertEqual(self.raw().execute("PRAGMA journal_mode").fetchone()[0], "wal")

    def test_database_file_is_owner_only(self):
        self.open()
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_schema_version_moves_from_zero_to_one_on_open(self):
        conn = sqlite3.connect(str(self.path))
        conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.execute("INSERT INTO meta VALUES ('schema_version', '0')")
        conn.commit()
        conn.close()
        store = self.open()
        self.assertEqual(store.schema_version(), 1)
        row = self.raw().execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
        self.assertEqual(row[0], "1")

    def test_reopening_keeps_the_journal(self):
        store = self.open()
        notice = store.add_notice("первая")
        store.close()
        reopened = self.open()
        self.assertEqual(reopened.schema_version(), 1)
        self.assertEqual(self.raw().execute("SELECT id, text FROM events").fetchall(), [(notice, "первая")])

    def test_a_newer_schema_is_refused_and_left_in_place(self):
        self.open().close()
        conn = sqlite3.connect(str(self.path))
        conn.execute("UPDATE meta SET value = '99' WHERE key = 'schema_version'")
        conn.commit()
        conn.close()
        with self.assertRaises(StoreError):
            Store.open(self.path)
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir() if "corrupt" in p.name), [])

    def test_foreign_keys_are_enforced(self):
        store = self.open()
        with self.assertRaises(sqlite3.IntegrityError):
            store.add_event(session=4242, kind="prompt", text="x")

    def test_null_session_is_allowed_only_for_a_notice(self):
        store = self.open()
        store.add_notice("уровень почтового ящика")
        with self.assertRaises(sqlite3.IntegrityError):
            store.add_event(session=None, kind="prompt", text="x")

    def test_event_ids_are_never_reused_after_a_purge(self):
        store = self.open()
        first = store.add_notice("a")
        conn = self.raw()
        conn.execute("DELETE FROM events")
        conn.commit()
        self.assertGreater(store.add_notice("b"), first)


class FullTextTest(StoreCase):
    def match(self, query: str):
        return [row[0] for row in self.raw().execute(
            "SELECT rowid FROM events_fts WHERE events_fts MATCH ? ORDER BY rowid", (query,))]

    def test_fts_rows_follow_insert_update_and_delete(self):
        store = self.open()
        session = add_session(self.path)
        event = store.add_event(session=session, kind="prompt", text="Почини Импорт заказов")
        self.assertEqual(self.match("импорт"), [event])
        conn = self.raw()
        conn.execute("UPDATE events SET text = 'другой текст' WHERE id = ?", (event,))
        conn.commit()
        self.assertEqual(self.match("импорт"), [])
        self.assertEqual(self.match("ДРУГОЙ"), [event])
        conn.execute("DELETE FROM events WHERE id = ?", (event,))
        conn.commit()
        self.assertEqual(self.match("другой"), [])
        conn.execute("INSERT INTO events_fts(events_fts) VALUES ('integrity-check')")

    def test_diacritics_are_folded(self):
        store = self.open()
        event = store.add_notice("café crème")
        self.assertEqual(self.match("cafe"), [event])


class TruncationTest(StoreCase):
    def stored(self, store: Store, text: str) -> str:
        event = store.add_notice(text)
        return self.raw().execute("SELECT text FROM events WHERE id = ?", (event,)).fetchone()[0]

    def test_text_at_the_limit_is_kept_whole(self):
        store = self.open()
        text = "a" * MAX_TEXT_BYTES
        self.assertEqual(self.stored(store, text), text)

    def test_longer_text_is_cut_on_a_character_boundary_with_a_marker(self):
        store = self.open()
        text = "ж" * 35000  # 70000 bytes; the 41-byte marker leaves an odd room, inside a two-byte character
        stored = self.stored(store, text)
        self.assertLessEqual(len(stored.encode("utf-8")), MAX_TEXT_BYTES)
        self.assertTrue(stored.endswith("[усечено: исходно 69 КБ]"), stored[-40:])
        body = stored[:stored.rindex("\n[усечено")]
        self.assertTrue(text.startswith(body))
        self.assertNotIn("\ufffd", stored)
        self.assertGreater(len(body.encode("utf-8")), MAX_TEXT_BYTES - 64)


class CorruptDatabaseTest(StoreCase):
    def test_garbage_is_set_aside_and_a_new_journal_starts_with_a_notice(self):
        self.path.write_bytes(b"not a database at all " * 500)
        (self.tmp / "mailbox.db-wal").write_bytes(b"stale wal")
        store = self.open()
        aside = [p.name for p in self.tmp.iterdir() if p.name.startswith("mailbox.db.corrupt-")]
        main = [name for name in aside if not name.endswith(("-wal", "-shm"))]
        self.assertEqual(len(main), 1, aside)
        self.assertRegex(main[0], r"^mailbox\.db\.corrupt-\d{8}T\d{6}$")
        self.assertEqual((self.tmp / main[0]).read_bytes()[:22], b"not a database at all ")
        wal = self.tmp / "mailbox.db-wal"
        self.assertFalse(wal.exists() and b"stale wal" in wal.read_bytes())
        self.assertEqual(store.replaced, self.tmp / main[0])
        self.assertEqual(store.schema_version(), 1)
        rows = self.raw().execute("SELECT session, kind, text FROM events ORDER BY id").fetchall()
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0][0])
        self.assertEqual(rows[0][1], "notice")
        self.assertIn(main[0], rows[0][2])

    def test_sidecars_kept_alive_by_another_process_move_with_the_database(self):
        # SQLite deletes the WAL of the refused file on close unless another connection holds it: this is that case.
        for suffix, body in (("", b"db"), ("-wal", b"wal"), ("-shm", b"shm")):
            (self.tmp / f"mailbox.db{suffix}").write_bytes(body)
        target = store_module._quarantine(self.path)
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()),
                         sorted([target.name, target.name + "-wal", target.name + "-shm"]))
        self.assertEqual((self.tmp / (target.name + "-wal")).read_bytes(), b"wal")

    def test_a_second_quarantine_in_the_same_second_does_not_overwrite_the_first(self):
        self.path.write_bytes(b"one")
        first = store_module._quarantine(self.path)
        self.path.write_bytes(b"two")
        second = store_module._quarantine(self.path)
        self.assertNotEqual(first, second)
        self.assertEqual(first.read_bytes(), b"one")
        self.assertEqual(second.read_bytes(), b"two")

    def test_a_healthy_database_is_not_replaced(self):
        self.open().close()
        store = self.open()
        self.assertIsNone(store.replaced)
        self.assertEqual(self.raw().execute("SELECT count(*) FROM events").fetchone()[0], 0)


class WriteErrorTest(StoreCase):
    def test_operational_error_becomes_a_write_error_and_clears_on_success(self):
        store = self.open(busy_timeout_ms=50)
        locker = sqlite3.connect(str(self.path), isolation_level=None)
        self.addCleanup(locker.close)
        locker.execute("BEGIN EXCLUSIVE")
        with self.assertRaises(StoreWriteError):
            store.add_notice("blocked")
        self.assertIsNotNone(store.write_error)
        self.assertIn("locked", store.write_error)
        locker.execute("ROLLBACK")
        store.add_notice("passes")
        self.assertIsNone(store.write_error)
        texts = [row[0] for row in self.raw().execute("SELECT text FROM events")]
        self.assertEqual(texts, ["passes"])

    def test_store_write_error_is_a_store_error(self):
        self.assertTrue(issubclass(StoreWriteError, store_module.StoreError))


class PurgeTest(StoreCase):
    """30-day retention (tasks.md T019, FR-011, FR-029, SC-007, data-model.md §Retention)."""

    NOW = datetime(2026, 12, 18, 21, 0, tzinfo=timezone.utc)

    def ago(self, days: float) -> str:
        return (self.NOW - timedelta(days=days)).isoformat(timespec="milliseconds")

    def setUp(self):
        super().setUp()
        self.store = self.open()
        self.conn = self.raw()

    def session(self, pid, state="idle"):
        session_id = add_session(self.path, pid=pid, name=f"proj-{pid}")
        if state != "idle":
            self.store.transition(session_id, lambda current: state, at=self.ago(0))
        return session_id

    def message(self, session, status, days):
        cur = self.conn.execute("INSERT INTO messages (session, text, created_at, status) VALUES (?, 'm', ?, ?)",
                                (session, self.ago(days), status))
        self.conn.commit()
        return cur.lastrowid

    def ids(self, table):
        return sorted(row[0] for row in self.conn.execute(f"SELECT id FROM {table}"))

    def test_events_older_than_30_days_go_with_their_search_rows_and_29_days_stay(self):
        session = self.session(1)
        old = self.store.add_event(session=session, kind="prompt", text="старый импорт", at=self.ago(31))
        kept = self.store.add_event(session=session, kind="prompt", text="свежий импорт", at=self.ago(29))
        self.store.purge(now=self.NOW)
        self.assertEqual(self.ids("events"), [kept])
        matches = [row[0] for row in self.conn.execute("SELECT rowid FROM events_fts WHERE events_fts MATCH 'импорт'")]
        self.assertEqual(matches, [kept])
        self.assertNotIn(old, matches)
        self.conn.execute("INSERT INTO events_fts (events_fts) VALUES ('integrity-check')")

    def test_finished_messages_and_access_rows_older_than_30_days_go(self):
        session = self.session(1)
        self.store.add_event(session=session, kind="prompt", text="x", at=self.ago(1))
        gone = [self.message(session, "delivered", 31), self.message(session, "undelivered", 31)]
        kept = [self.message(session, "delivered", 29), self.message(session, "queued", 31)]
        self.store.log_access(tool="status", target=None, text_len=None, client_ip=None, outcome="ok",
                              at=self.ago(31))
        self.store.log_access(tool="status", target=None, text_len=None, client_ip=None, outcome="ok",
                              at=self.ago(29))
        self.store.purge(now=self.NOW)
        self.assertEqual(self.ids("messages"), sorted(kept))
        self.assertTrue(set(gone).isdisjoint(self.ids("messages")))
        self.assertEqual([row[0] for row in self.conn.execute("SELECT at FROM access_log")], [self.ago(29)])

    def test_a_reply_link_to_a_purged_message_is_cleared(self):
        session = self.session(1)
        message = self.message(session, "delivered", 31)
        reply = self.store.add_event(session=session, kind="result", text="ответ", at=self.ago(1), reply_to=message)
        self.store.purge(now=self.NOW)
        self.assertEqual(self.conn.execute("SELECT reply_to FROM events WHERE id = ?", (reply,)).fetchone(), (None,))

    def test_finished_sessions_left_without_events_go_after_their_rows(self):
        emptied = self.session(1, "ended")
        self.store.add_event(session=emptied, kind="prompt", text="x", at=self.ago(31))
        self.message(emptied, "delivered", 31)
        lost = self.session(2, "lost")
        busy = self.session(3, "ended")
        self.store.add_event(session=busy, kind="prompt", text="x", at=self.ago(2))
        live = self.session(4)
        self.store.purge(now=self.NOW)
        self.assertEqual(self.ids("sessions"), sorted([busy, live]))
        self.assertNotIn(lost, self.ids("sessions"))

    def test_the_pass_is_recorded(self):
        self.store.purge(now=self.NOW)
        row = self.conn.execute("SELECT value FROM meta WHERE key = 'last_purge'").fetchone()
        self.assertEqual(row[0], self.NOW.isoformat(timespec="milliseconds"))

    def test_the_counts_are_returned(self):
        session = self.session(1, "lost")
        self.store.add_event(session=session, kind="prompt", text="x", at=self.ago(40))
        self.assertEqual(self.store.purge(now=self.NOW),
                         {"events": 1, "messages": 0, "access_log": 0, "sessions": 1})


class TimestampTest(StoreCase):
    def test_event_time_defaults_to_now_in_utc_iso(self):
        store = self.open()
        event = store.add_notice("x")
        at = self.raw().execute("SELECT at FROM events WHERE id = ?", (event,)).fetchone()[0]
        self.assertTrue(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}\+00:00", at), at)

    def test_event_time_given_by_the_caller_is_kept(self):
        store = self.open()
        event = store.add_notice("x", at="2026-12-01T10:00:00.000+00:00")
        at = self.raw().execute("SELECT at FROM events WHERE id = ?", (event,)).fetchone()[0]
        self.assertEqual(at, "2026-12-01T10:00:00.000+00:00")


if __name__ == "__main__":
    unittest.main()
