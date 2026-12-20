"""Journal store of the Duet mailbox (data-model.md)."""
import os
import re
import secrets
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
from duet_mailbox.store import Observation, Store, StoreError, StoreWriteError  # noqa: E402

TABLES = {"sessions", "conversations", "events", "events_fts", "messages", "access_log", "cursor", "meta"}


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
        self.assertEqual(store.schema_version(), 4)

    def test_the_waiters_table_of_schema_v1_is_dropped_by_v3(self):
        conn = sqlite3.connect(str(self.path))
        conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        for version in (1, 2):
            for statement in store_module.MIGRATIONS[version]:
                conn.execute(statement)
        conn.execute("INSERT INTO meta VALUES ('schema_version', '2')")
        conn.commit()
        conn.close()
        self.assertIn("waiters", self.tables())
        self.open()
        self.assertNotIn("waiters", self.tables())

    def tables(self):
        return {row[0] for row in self.raw().execute("SELECT name FROM sqlite_master WHERE type = 'table'")}

    def test_the_account_column_of_schema_v3_is_dropped_by_v4_and_the_sessions_stay(self):
        conn = sqlite3.connect(str(self.path))
        conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        for version in (1, 2, 3):
            for statement in store_module.MIGRATIONS[version]:
                conn.execute(statement)
        conn.execute("INSERT INTO meta VALUES ('schema_version', '3')")
        conn.execute("INSERT INTO sessions (pid, proc_start, name, cwd, account, state, state_since, last_activity) "
                     "VALUES (1, 'x', 'proj-abc', '/tmp', 'work', 'idle', 'a', 'a')")
        conn.commit()
        conn.close()
        self.open()
        columns = {row[1] for row in self.raw().execute("PRAGMA table_info(sessions)")}
        self.assertNotIn("account", columns)
        self.assertEqual(self.raw().execute("SELECT name FROM sessions").fetchall(), [("proj-abc",)])

    def test_columns_named_by_the_data_model(self):
        self.open()
        conn = self.raw()
        columns = {table: {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
                   for table in ("sessions", "messages", "events", "conversations")}
        self.assertIn("awaiting_reply", columns["sessions"])
        self.assertIn("reported_at", columns["messages"])
        self.assertIn("redacted_at", columns["messages"])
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

    def test_schema_version_moves_from_zero_to_the_current_one_on_open(self):
        conn = sqlite3.connect(str(self.path))
        conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.execute("INSERT INTO meta VALUES ('schema_version', '0')")
        conn.commit()
        conn.close()
        store = self.open()
        self.assertEqual(store.schema_version(), 4)
        row = self.raw().execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
        self.assertEqual(row[0], "4")

    def test_reopening_keeps_the_journal(self):
        store = self.open()
        notice = store.add_notice("первая")
        store.close()
        reopened = self.open()
        self.assertEqual(reopened.schema_version(), 4)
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

    def test_longer_text_is_cut_between_words_with_a_marker(self):
        store = self.open()
        text = "жжж " * 10000  # 70000 bytes; the 41-byte marker leaves a room that ends inside a character
        stored = self.stored(store, text)
        self.assertLessEqual(len(stored.encode("utf-8")), MAX_TEXT_BYTES)
        self.assertTrue(stored.endswith("[усечено: исходно 69 КБ]"), stored[-40:])
        body = stored[:stored.rindex("\n[усечено")]
        self.assertTrue(text.startswith(body))
        self.assertEqual(body.split()[-1], "жжж")  # a whole word, never half of one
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
        self.assertEqual(store.schema_version(), 4)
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


class RedactedTextTest(StoreCase):
    """Raw Duet text lives in `messages.text` only while the message is queued (FR-010)."""

    AT = "2026-12-18T21:00:00.000+00:00"

    def setUp(self):
        super().setUp()
        self.store = self.open()
        self.session = add_session(self.path, name="proj-abc")

    def queue(self, text="как отправлено"):
        queued = self.store.enqueue(name="proj-abc", text=text, at=self.AT, since="2026-12-18T20:59:00.000+00:00",
                                    limit=30)
        return queued.message_id

    def row(self, message):
        return self.raw().execute("SELECT status, text, redacted_at FROM messages WHERE id = ?", (message,)).fetchone()

    def test_a_queued_message_holds_its_text_as_sent_and_is_not_pending(self):
        message = self.queue()
        self.assertEqual(self.row(message), ("queued", "как отправлено", None))
        self.assertEqual(self.store.unredacted(), [])

    def test_a_claimed_message_is_pending_and_the_claim_still_hands_over_the_raw_text(self):
        message = self.queue()
        claim = self.store.claim(self.session, by="stop", at=self.AT)
        self.assertEqual(claim.messages, ((message, "как отправлено"),))
        self.assertEqual(self.store.unredacted(), [(message, "как отправлено")])

    def test_a_message_left_undelivered_is_pending(self):
        message = self.queue()
        self.store.transition(self.session, lambda current: "ended", at=self.AT, end_reason="logout")
        self.assertEqual(self.row(message)[0], "undelivered")
        self.assertEqual(self.store.unredacted(), [(message, "как отправлено")])

    def test_replacing_the_text_ends_the_pending_state_once(self):
        message = self.queue()
        self.store.claim(self.session, by="stop", at=self.AT)
        self.store.set_redacted([(message, "первая очистка")])
        self.assertEqual(self.store.unredacted(), [])
        status, text, redacted_at = self.row(message)
        self.assertEqual((status, text), ("delivered", "первая очистка"))
        self.assertIsNotNone(redacted_at)
        self.store.set_redacted([(message, "вторая")])
        self.assertEqual(self.row(message), (status, "первая очистка", redacted_at))

    def test_a_queued_message_keeps_its_text_whatever_is_passed(self):
        message = self.queue()
        self.store.set_redacted([(message, "подмена")])
        self.assertEqual(self.row(message), ("queued", "как отправлено", None))

    def test_pending_messages_come_oldest_first_and_within_the_limit(self):
        ids = [self.queue(f"сообщение {n}") for n in range(3)]
        self.store.claim(self.session, by="stop", at=self.AT)
        self.assertEqual([message for message, _ in self.store.unredacted(limit=2)], ids[:2])

    def test_the_journal_write_of_a_delivered_batch_puts_the_cut_text_into_the_message(self):
        first, second = self.queue("раз"), self.queue("два")
        self.store.claim(self.session, by="stop", at=self.AT)
        self.store.add_from_duet(self.session, at=self.AT, conversation=None,
                                 messages=[(first, "раз [вырезано]"), (second, "два")])
        self.assertEqual([self.row(message)[1] for message in (first, second)], ["раз [вырезано]", "два"])
        self.assertEqual(self.store.unredacted(), [])
        events = self.raw().execute("SELECT kind, text FROM events ORDER BY id").fetchall()
        self.assertEqual(events, [("from_duet", "раз [вырезано]"), ("from_duet", "два")])

    def test_an_undelivered_message_is_shown_only_after_its_text_is_cut(self):
        message = self.queue("сырой текст")
        self.store.transition(self.session, lambda current: "ended", at=self.AT, end_reason="logout")
        self.assertEqual(self.store.take_undelivered(session=None, at=self.AT), [])
        self.assertIsNone(self.raw().execute("SELECT reported_at FROM messages").fetchone()[0])
        self.store.set_redacted([(message, "чистый текст")])
        self.assertEqual(self.store.take_undelivered(session=None, at=self.AT),
                         [(message, self.session, "чистый текст")])
        self.assertEqual(self.store.take_undelivered(session=None, at=self.AT), [])

    def in_files(self, needle: str) -> dict:
        """Which database files hold `needle` as bytes."""
        found = {}
        for suffix in ("", "-wal"):
            path = self.path.with_name(self.path.name + suffix)
            found[suffix or "db"] = path.exists() and needle.encode("utf-8") in path.read_bytes()
        return found

    def test_set_redacted_counts_the_rows_it_cut(self):
        first, second = self.queue("раз"), self.queue("два")
        self.store.claim(self.session, by="stop", at=self.AT)
        self.assertEqual(self.store.set_redacted([(first, "a"), (second, "b")]), 2)
        self.assertEqual(self.store.set_redacted([(first, "again"), (999, "none")]), 0)

    def test_the_cut_text_is_in_no_database_file_once_the_wal_is_checkpointed(self):
        needle = "сырой-" + secrets.token_hex(12)
        message = self.queue(f"ключ {needle}")
        self.store.claim(self.session, by="stop", at=self.AT)
        self.assertEqual(self.store.set_redacted([(message, "ключ [секрет вырезан]")]), 1)
        self.assertTrue(self.in_files(needle)["-wal"], "the WAL is where the text outlives the UPDATE")
        self.store.checkpoint()
        self.assertEqual(self.in_files(needle), {"db": False, "-wal": False})
        self.assertEqual(self.path.with_name("mailbox.db-wal").stat().st_size, 0)

    def test_the_text_a_journal_write_replaces_is_gone_too(self):
        needle = "сырой-" + secrets.token_hex(12)
        message = self.queue(f"ключ {needle}")
        self.store.claim(self.session, by="stop", at=self.AT)
        self.store.add_from_duet(self.session, at=self.AT, conversation=None, messages=[(message, "ключ [вырезан]")])
        self.store.checkpoint()
        self.assertEqual(self.in_files(needle), {"db": False, "-wal": False})

    def test_a_row_the_retention_pass_deletes_is_zeroed_in_the_file(self):
        needle = "сырой-" + secrets.token_hex(12)
        conn = self.raw()
        conn.execute("UPDATE sessions SET state = 'ended'")  # the purge deletes messages of any session
        conn.execute("INSERT INTO messages (session, text, created_at, status) VALUES (?, ?, ?, 'delivered')",
                     (self.session, f"ключ {needle}", "2026-01-01T00:00:00.000+00:00"))
        conn.commit()
        self.store.checkpoint()
        self.assertTrue(self.in_files(needle)["db"], "the text is in the file before the pass")
        self.store.purge(now=datetime(2026, 12, 18, tzinfo=timezone.utc))
        self.store.checkpoint()
        self.assertEqual(self.in_files(needle), {"db": False, "-wal": False})

    def test_messages_of_a_database_before_the_column_are_pending_after_the_migration(self):
        conn = sqlite3.connect(str(self.path.with_name("old.db")))
        conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        for statement in store_module.MIGRATIONS[1]:
            conn.execute(statement)
        conn.execute("INSERT INTO meta VALUES ('schema_version', '1')")
        conn.execute("INSERT INTO sessions (pid, proc_start, name, cwd, state, state_since, last_activity) "
                     "VALUES (1, 'x', 'proj-old', '/tmp', 'ended', ?, ?)", (self.AT, self.AT))
        conn.execute("INSERT INTO messages (session, text, created_at, status) "
                     "VALUES (1, 'старый сырой', ?, 'delivered')", (self.AT,))
        conn.commit()
        conn.close()
        old = Store.open(self.path.with_name("old.db"))
        self.addCleanup(old.close)
        self.assertEqual(old.schema_version(), 4)
        self.assertEqual(old.unredacted(), [(1, "старый сырой")])


class UnclaimTest(StoreCase):
    """A batch claimed for a waiter whose client left before the answer (contracts/hook-socket.md §Claim)."""

    BEFORE = "2026-12-18T20:00:00.000+00:00"
    AT = "2026-12-18T21:00:00.000+00:00"
    LATER = "2026-12-18T21:05:00.000+00:00"

    def setUp(self):
        super().setUp()
        self.store = self.open()
        self.session = add_session(self.path, name="proj-abc")
        conn = self.raw()
        conn.execute("UPDATE sessions SET state_since = ?", (self.BEFORE,))
        conn.commit()
        self.message = self.store.enqueue(name="proj-abc", text="как отправлено", at=self.AT,
                                          since="2026-12-18T20:59:00.000+00:00", limit=30).message_id
        self.claim = self.store.claim(self.session, by="waiter", at=self.AT, only_in="idle",
                                      decide=lambda current: "working")

    def state(self):
        return self.raw().execute("SELECT state, state_since, awaiting_reply FROM sessions").fetchone()

    def message_row(self):
        return self.raw().execute("SELECT status, claimed_at, claimed_by, text FROM messages").fetchone()

    def test_the_batch_and_the_session_go_back_as_they_were(self):
        self.assertEqual(self.state(), ("working", self.AT, self.message))
        self.assertEqual(self.store.unclaim(self.session, self.claim), "queued")
        self.assertEqual(self.message_row(), ("queued", None, None, "как отправлено"))
        self.assertEqual(self.state(), ("idle", self.BEFORE, None))
        self.assertEqual(self.store.unredacted(), [])

    def test_a_prompt_recorded_in_between_keeps_its_turn(self):
        self.store.observe(Observation(session=self.session, at=self.LATER, kind="prompt", text="автор",
                                       reset_awaiting=True, decide=lambda current: "working"))
        self.assertEqual(self.store.unclaim(self.session, self.claim), "queued")
        self.assertEqual(self.message_row()[0], "queued")
        self.assertEqual(self.state(), ("working", self.AT, None))

    def test_an_interrupt_recorded_in_between_keeps_its_state_and_drops_the_reply_link(self):
        self.store.transition(self.session, lambda current: "idle", at=self.LATER)
        self.store.unclaim(self.session, self.claim)
        self.assertEqual(self.state(), ("idle", self.LATER, None))

    def test_a_session_that_ended_in_between_gets_the_batch_undelivered(self):
        self.store.transition(self.session, lambda current: "ended", at=self.LATER, end_reason="logout")
        self.assertEqual(self.store.unclaim(self.session, self.claim), "undelivered")
        self.assertEqual(self.message_row()[0], "undelivered")
        self.assertEqual(self.store.unredacted(), [(self.message, "как отправлено")])
        self.assertEqual(self.state()[0], "ended")


class ConversationEndTest(StoreCase):
    """The latest end of a conversation: a waiter older than it belongs to a conversation that is over."""

    def setUp(self):
        super().setUp()
        self.store = self.open()
        self.session = add_session(self.path)

    def moment(self, minute):
        return f"2026-12-18T21:{minute:02d}:00.000+00:00"

    def end(self, session, conversation, minute):
        self.store.observe(Observation(session=session, at=self.moment(minute), conversation=conversation,
                                       end_conversation=True))

    def test_none_while_no_conversation_has_ended_whatever_the_prompts(self):
        self.store.add_event(session=self.session, kind="prompt", text="запрос", at=self.moment(5))
        self.assertIsNone(self.store.last_conversation_end(self.session))

    def test_the_latest_end_counts_whatever_the_order_of_writing(self):
        self.end(self.session, "conv-2", 9)
        self.end(self.session, "conv-1", 3)
        self.assertEqual(self.store.last_conversation_end(self.session), self.moment(9))

    def test_another_session_does_not_count(self):
        other = add_session(self.path, pid=202, name="proj-other")
        self.end(other, "conv-other", 9)
        self.assertIsNone(self.store.last_conversation_end(self.session))


class PurgeTest(StoreCase):
    """30-day retention (FR-011, FR-029, SC-007, data-model.md §Retention)."""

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
