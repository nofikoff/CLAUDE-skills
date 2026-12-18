"""SQLite journal of the Duet mailbox; schema and rules: specs/023-duet-mailbox/data-model.md.

Every write goes through a method here. Methods are synchronous and serialised on one connection: intake and
tools call them through `asyncio.to_thread`, so a slow write never stalls the socket loop.
"""
from __future__ import annotations

import contextlib
import dataclasses
import os
import sqlite3
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .protocol import clip_text, utc_now

SCHEMA_VERSION = 1
DEFAULT_BUSY_TIMEOUT_MS = 1000
RETENTION = timedelta(days=30)
SESSION_STATES = ("idle", "working", "waiting_permission", "waiting_input", "ended", "lost")
TERMINAL_STATES = ("ended", "lost")
EVENT_KINDS = ("prompt", "result", "from_duet", "notice")


@dataclasses.dataclass(frozen=True)
class SessionRow:
    id: int
    pid: int
    proc_start: str
    name: str
    title: str | None
    cwd: str
    account: str | None
    state: str
    state_since: str
    last_activity: str
    ended_at: str | None
    end_reason: str | None
    awaiting_reply: int | None


_SESSION_SELECT = f"SELECT {', '.join(field.name for field in dataclasses.fields(SessionRow))} FROM sessions"


@dataclasses.dataclass(frozen=True)
class Observation:
    """What one hook event writes, applied in one transaction by `Store.observe`."""

    session: int
    at: str
    uid: str | None = None
    conversation: str | None = None
    # SessionStart: the conversation opens, or reopens when this start is newer than its end (/resume).
    source: str | None = None
    end_conversation: bool = False
    # Journal row, if the event leaves one.
    kind: str | None = None
    text: str = ""
    title: str | None = None
    reset_awaiting: bool = False
    decide: Callable[[str], str | None] | None = None
    end_reason: str | None = None


@dataclasses.dataclass(frozen=True)
class Observed:
    event: int | None
    before: str
    after: str
    # False: the event is older than the session's state and changed neither it nor the reply link.
    current: bool


def _in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


_META = "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"

# AUTOINCREMENT on sessions, events and messages: their ids reach Duet (cursor, message_id), and a purge that
# empties a table would otherwise hand the next row an id Duet has already seen.
# Journal rows (events, messages) keep the default NO ACTION on their session: a session that still holds
# them cannot be deleted by accident, the purge has to say what goes first.
_SCHEMA_V1 = (
    f"""CREATE TABLE sessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        pid INTEGER NOT NULL,
        proc_start TEXT NOT NULL,
        name TEXT NOT NULL UNIQUE,
        title TEXT,
        cwd TEXT NOT NULL,
        account TEXT,
        state TEXT NOT NULL CHECK (state IN ({_in(SESSION_STATES)})),
        state_since TEXT NOT NULL,
        last_activity TEXT NOT NULL,
        ended_at TEXT,
        end_reason TEXT,
        awaiting_reply INTEGER REFERENCES messages (id) ON DELETE SET NULL,
        UNIQUE (pid, proc_start)
    )""",
    """CREATE TABLE conversations (
        session_id TEXT PRIMARY KEY,
        session INTEGER NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
        started_at TEXT NOT NULL,
        source TEXT,
        ended_at TEXT
    )""",
    # uid: one per hook event; the same event can arrive from the socket and again from the spool.
    f"""CREATE TABLE events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        uid TEXT UNIQUE,
        session INTEGER REFERENCES sessions (id),
        conversation TEXT REFERENCES conversations (session_id) ON DELETE SET NULL,
        at TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ({_in(EVENT_KINDS)})),
        text TEXT NOT NULL,
        reply_to INTEGER REFERENCES messages (id) ON DELETE SET NULL,
        CHECK (session IS NOT NULL OR kind = 'notice')
    )""",
    "CREATE INDEX events_by_session ON events (session, id)",
    "CREATE INDEX events_by_at ON events (at)",
    """CREATE VIRTUAL TABLE events_fts USING fts5 (
        text, content = 'events', content_rowid = 'id', tokenize = 'unicode61 remove_diacritics 2'
    )""",
    """CREATE TRIGGER events_fts_insert AFTER INSERT ON events BEGIN
        INSERT INTO events_fts (rowid, text) VALUES (new.id, new.text);
    END""",
    """CREATE TRIGGER events_fts_delete AFTER DELETE ON events BEGIN
        INSERT INTO events_fts (events_fts, rowid, text) VALUES ('delete', old.id, old.text);
    END""",
    """CREATE TRIGGER events_fts_update AFTER UPDATE OF text ON events BEGIN
        INSERT INTO events_fts (events_fts, rowid, text) VALUES ('delete', old.id, old.text);
        INSERT INTO events_fts (rowid, text) VALUES (new.id, new.text);
    END""",
    """CREATE TABLE messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        session INTEGER NOT NULL REFERENCES sessions (id),
        text TEXT NOT NULL,
        created_at TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'delivered', 'undelivered')),
        claimed_at TEXT,
        claimed_by TEXT CHECK (claimed_by IN ('stop', 'waiter')),
        reported_at TEXT
    )""",
    "CREATE INDEX messages_by_session ON messages (session, status)",
    "CREATE INDEX messages_by_created ON messages (created_at)",
    """CREATE TABLE waiters (
        session INTEGER PRIMARY KEY REFERENCES sessions (id) ON DELETE CASCADE,
        generation INTEGER NOT NULL,
        started_at TEXT NOT NULL
    )""",
    """CREATE TABLE access_log (
        id INTEGER PRIMARY KEY,
        at TEXT NOT NULL,
        tool TEXT NOT NULL,
        target TEXT,
        text_len INTEGER,
        client_ip TEXT,
        outcome TEXT NOT NULL
    )""",
    "CREATE INDEX access_log_by_at ON access_log (at)",
    "CREATE TABLE cursor (id INTEGER PRIMARY KEY CHECK (id = 1), last_event_id INTEGER NOT NULL)",
    "INSERT INTO cursor (id, last_event_id) VALUES (1, 0)",
)

MIGRATIONS: dict[int, tuple[str, ...]] = {1: _SCHEMA_V1}


class StoreError(Exception):
    """The journal cannot be opened as this version expects it."""


class StoreWriteError(StoreError):
    """A write failed on the database itself (disk full, lock); the caller falls back to the spool."""


class _Corrupt(Exception):
    pass


def _is_corruption(exc: sqlite3.Error) -> bool:
    name = getattr(exc, "sqlite_errorname", "")
    return name == "SQLITE_NOTADB" or name.startswith("SQLITE_CORRUPT")


def _connect(path: Path, busy_timeout_ms: int) -> sqlite3.Connection:
    # Created owner-only before SQLite sees it: SQLite gives the -wal and -shm files the mode of the database.
    path.touch(mode=0o600, exist_ok=True)
    os.chmod(path, 0o600)
    conn = sqlite3.connect(str(path), isolation_level=None, check_same_thread=False)
    try:
        conn.execute(f"PRAGMA busy_timeout = {int(busy_timeout_ms)}")
        rows = conn.execute("PRAGMA quick_check").fetchall()
        if rows != [("ok",)]:
            raise _Corrupt("quick_check: " + "; ".join(str(row[0]) for row in rows[:3]))
        conn.execute("PRAGMA foreign_keys = ON")  # off by default, per connection: no fk above is checked without it
        mode = conn.execute("PRAGMA journal_mode = WAL").fetchone()[0]
        if mode != "wal":
            raise StoreError(f"{path.name}: journal_mode stayed {mode}")
        conn.execute("PRAGMA synchronous = NORMAL")
    except sqlite3.DatabaseError as exc:
        conn.close()
        if _is_corruption(exc):
            raise _Corrupt(str(exc)) from exc
        raise StoreError(f"cannot open {path.name}: {exc}") from exc
    except BaseException:
        conn.close()
        raise
    return conn


def _quarantine(path: Path) -> Path:
    stamp = time.strftime("%Y%m%dT%H%M%S")
    target = path.with_name(f"{path.name}.corrupt-{stamp}")
    serial = 1
    while target.exists():
        target = path.with_name(f"{path.name}.corrupt-{stamp}-{serial}")
        serial += 1
    os.replace(path, target)
    # A WAL left beside a new database would be replayed into it.
    for suffix in ("-wal", "-shm", "-journal"):
        side = path.with_name(path.name + suffix)
        if side.exists():
            os.replace(side, target.with_name(target.name + suffix))
    return target


class Store:
    def __init__(self, conn: sqlite3.Connection, path: Path):
        self.path = path
        # Set when open() found a broken database and set it aside under this name.
        self.replaced: Path | None = None
        # Text of the last failed write, for status.write_error; the next successful write clears it.
        self.write_error: str | None = None
        self._conn = conn
        self._lock = threading.RLock()

    @classmethod
    def open(cls, path: Path, *, busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS) -> Store:
        path = Path(path)
        replaced: Path | None = None
        reason = ""
        try:
            conn = _connect(path, busy_timeout_ms)
        except _Corrupt as exc:
            reason = str(exc)
            replaced = _quarantine(path)
            conn = _connect(path, busy_timeout_ms)
        store = cls(conn, path)
        try:
            store._migrate()
            if replaced is not None:
                store.replaced = replaced
                store.add_notice(f"база журнала не открылась ({reason}) и заменена новой; "
                                 f"прежняя сохранена как {replaced.name}")
        except BaseException:
            store.close()
            raise
        return store

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextlib.contextmanager
    def _writing(self) -> Iterator[sqlite3.Connection]:
        conn = self._conn
        with self._lock:
            try:
                conn.execute("BEGIN IMMEDIATE")
                try:
                    yield conn
                    conn.execute("COMMIT")
                except BaseException:
                    if conn.in_transaction:
                        with contextlib.suppress(sqlite3.Error):
                            conn.execute("ROLLBACK")
                    raise
            except sqlite3.OperationalError as exc:
                self.write_error = f"{utc_now()}: {exc}"
                raise StoreWriteError(str(exc)) from exc
            self.write_error = None

    def _migrate(self) -> None:
        with self._writing() as conn:
            conn.execute(_META)
        version = self.schema_version()
        if version > SCHEMA_VERSION:
            raise StoreError(f"{self.path.name} has schema {version}, this mailbox knows up to {SCHEMA_VERSION}")
        for target in range(version + 1, SCHEMA_VERSION + 1):
            with self._writing() as conn:
                for statement in MIGRATIONS[target]:
                    conn.execute(statement)
                conn.execute("INSERT INTO meta (key, value) VALUES ('schema_version', ?) "
                             "ON CONFLICT (key) DO UPDATE SET value = excluded.value", (str(target),))

    def schema_version(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
        return int(row[0]) if row else 0

    def add_event(self, *, session: int | None, kind: str, text: str, at: str | None = None,
                  conversation: str | None = None, reply_to: int | None = None) -> int:
        with self._writing() as conn:
            cur = conn.execute(
                "INSERT INTO events (session, conversation, at, kind, text, reply_to) VALUES (?, ?, ?, ?, ?, ?)",
                (session, conversation, at or utc_now(), kind, clip_text(text), reply_to))
            return cur.lastrowid

    def add_notice(self, text: str, *, session: int | None = None, at: str | None = None,
                   conversation: str | None = None) -> int:
        """`session` None: a notice of the mailbox itself (replaced database, failed write)."""
        return self.add_event(session=session, kind="notice", text=text, at=at, conversation=conversation)

    # --- sessions -------------------------------------------------------------------------------------------

    @staticmethod
    def _session_where(conn: sqlite3.Connection, where: str, args: tuple) -> SessionRow | None:
        row = conn.execute(f"{_SESSION_SELECT} WHERE {where}", args).fetchone()
        return SessionRow(*row) if row else None

    def ensure_session(self, *, pid: int, proc_start: str, cwd: str, names: Iterable[str], at: str,
                       title: str | None = None, account: str | None = None) -> tuple[SessionRow, bool]:
        """The session of process (pid, proc_start), created idle under the first free name; (row, created)."""
        with self._writing() as conn:
            known = self._session_where(conn, "pid = ? AND proc_start = ?", (pid, proc_start))
            if known is not None:
                return known, False
            name = next((candidate for candidate in names
                         if conn.execute("SELECT 1 FROM sessions WHERE name = ?", (candidate,)).fetchone() is None),
                        None)
            if name is None:
                raise StoreError("every candidate name is taken")
            cur = conn.execute(
                "INSERT OR IGNORE INTO sessions (pid, proc_start, name, title, cwd, account, state, state_since, "
                "last_activity) VALUES (?, ?, ?, ?, ?, ?, 'idle', ?, ?)",
                (pid, proc_start, name, title, cwd, account, at, at))
            row = self._session_where(conn, "pid = ? AND proc_start = ?", (pid, proc_start))
            if row is None:
                raise StoreError(f"session {pid} was neither inserted nor found")
            return row, cur.rowcount == 1

    def session(self, session: int) -> SessionRow | None:
        with self._lock:
            return self._session_where(self._conn, "id = ?", (session,))

    def live_sessions(self) -> list[SessionRow]:
        with self._lock:
            rows = self._conn.execute(
                f"{_SESSION_SELECT} WHERE state NOT IN ({_in(TERMINAL_STATES)}) ORDER BY id").fetchall()
        return [SessionRow(*row) for row in rows]

    @staticmethod
    def _transition(conn: sqlite3.Connection, session: int, decide: Callable[[str], str | None] | None, *,
                    at: str, end_reason: str | None, activity: bool) -> tuple[str, str, bool]:
        """(before, after, current); `current` is False for an event older than the state it would replace."""
        row = conn.execute("SELECT state, state_since FROM sessions WHERE id = ?", (session,)).fetchone()
        if row is None:
            raise KeyError(session)
        before, since = row
        # Hooks run concurrently and the spool arrives late: a prompt older than the Stop already applied must
        # not reopen the turn. `at` strings share one UTC form, so they compare as times.
        current = at >= since
        after = (decide(before) or before) if decide is not None and current else before
        if after != before:
            terminal = after in TERMINAL_STATES
            conn.execute(
                "UPDATE sessions SET state = ?, state_since = ?, "
                "ended_at = CASE WHEN ? THEN ? ELSE ended_at END, "
                "end_reason = CASE WHEN ? = 'ended' THEN ? ELSE end_reason END WHERE id = ?",
                (after, at, terminal, at, after, end_reason, session))
        if activity:
            conn.execute("UPDATE sessions SET last_activity = MAX(last_activity, ?) WHERE id = ?", (at, session))
        return before, after, current

    def transition(self, session: int, decide: Callable[[str], str | None], *, at: str,
                   end_reason: str | None = None, activity: bool = True) -> tuple[str, str]:
        """Move the session to `decide(current state)` (None: stay); (before, after).

        `decide` runs inside the write transaction, so two events of one session cannot both read the same
        state. `activity`: the change comes from an event of the session, which moves last_activity forward.
        """
        with self._writing() as conn:
            before, after, _ = self._transition(conn, session, decide, at=at, end_reason=end_reason,
                                                activity=activity)
            return before, after

    def observe(self, obs: Observation) -> Observed | None:
        """Apply one hook event; None when its uid is already in the journal, and then nothing changes."""
        with self._writing() as conn:
            if obs.conversation is not None:
                conn.execute(
                    "INSERT INTO conversations (session_id, session, started_at, source) VALUES (?, ?, ?, ?) "
                    "ON CONFLICT (session_id) DO UPDATE SET "
                    "source = coalesce(conversations.source, excluded.source), "
                    "ended_at = CASE WHEN ? AND conversations.ended_at < excluded.started_at THEN NULL "
                    "ELSE conversations.ended_at END",
                    (obs.conversation, obs.session, obs.at, obs.source, obs.source is not None))
            event = None
            if obs.kind is not None:
                # The upsert form, not INSERT OR IGNORE: that would also swallow a CHECK or NOT NULL violation.
                cur = conn.execute(
                    "INSERT INTO events (uid, session, conversation, at, kind, text) VALUES (?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT (uid) DO NOTHING",
                    (obs.uid, obs.session, obs.conversation, obs.at, obs.kind, clip_text(obs.text)))
                if cur.rowcount == 0:
                    return None
                event = cur.lastrowid
            # An event without a row (start, end, interrupt) is not deduplicated: applied twice it changes
            # nothing, since the second copy is never newer than the state the first one set.
            if obs.end_conversation and obs.conversation is not None:
                conn.execute("UPDATE conversations SET ended_at = ? WHERE session_id = ? AND ended_at IS NULL",
                             (obs.at, obs.conversation))
            before, after, current = self._transition(conn, obs.session, obs.decide, at=obs.at,
                                                      end_reason=obs.end_reason, activity=True)
            if obs.title is not None:
                conn.execute("UPDATE sessions SET title = ? WHERE id = ? AND (? OR title IS NULL)",
                             (obs.title, obs.session, current))
            if obs.reset_awaiting and current:
                conn.execute("UPDATE sessions SET awaiting_reply = NULL WHERE id = ?", (obs.session,))
            return Observed(event, before, after, current)

    def has_event(self, uid: str) -> bool:
        with self._lock:
            return self._conn.execute("SELECT 1 FROM events WHERE uid = ?", (uid,)).fetchone() is not None

    # --- reads for the tools, and their two writes -----------------------------------------------------------

    @contextlib.contextmanager
    def reading(self) -> Iterator[sqlite3.Connection]:
        """The connection for a group of reads; holding the lock keeps writes of other threads out between them."""
        with self._lock:
            yield self._conn

    def advance_cursor(self, event_id: int) -> None:
        """Duet has read up to `event_id`; never moves back, so a slower concurrent read cannot undo a faster one."""
        with self._writing() as conn:
            conn.execute("UPDATE cursor SET last_event_id = MAX(last_event_id, ?) WHERE id = 1", (event_id,))

    def purge(self, *, now: datetime | None = None) -> dict[str, int]:
        """One retention pass (data-model.md §Retention); rows removed per table.

        Events and messages reference their session with NO ACTION, so they go first and the sessions they
        leave empty go last.
        """
        now = now or datetime.now(timezone.utc)
        cutoff = (now - RETENTION).isoformat(timespec="milliseconds")
        with self._writing() as conn:
            removed = {
                "events": conn.execute("DELETE FROM events WHERE at < ?", (cutoff,)).rowcount,
                "messages": conn.execute(
                    "DELETE FROM messages WHERE status IN ('delivered', 'undelivered') AND created_at < ?",
                    (cutoff,)).rowcount,
                "access_log": conn.execute("DELETE FROM access_log WHERE at < ?", (cutoff,)).rowcount,
                "sessions": conn.execute(
                    f"DELETE FROM sessions WHERE state IN ({_in(TERMINAL_STATES)}) "
                    "AND NOT EXISTS (SELECT 1 FROM events WHERE events.session = sessions.id) "
                    "AND NOT EXISTS (SELECT 1 FROM messages WHERE messages.session = sessions.id)").rowcount,
            }
            conn.execute("INSERT INTO meta (key, value) VALUES ('last_purge', ?) "
                         "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                         (now.astimezone(timezone.utc).isoformat(timespec="milliseconds"),))
        return removed

    def log_access(self, *, tool: str, target: str | None, text_len: int | None, client_ip: str | None,
                   outcome: str, at: str | None = None) -> None:
        with self._writing() as conn:
            conn.execute("INSERT INTO access_log (at, tool, target, text_len, client_ip, outcome) "
                         "VALUES (?, ?, ?, ?, ?, ?)", (at or utc_now(), tool, target, text_len, client_ip, outcome))
