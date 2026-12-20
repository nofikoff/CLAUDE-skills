"""Unix socket the hooks talk to: one JSON line in, one JSON line out (contracts/hook-socket.md).

`Intake` owns framing, the protocol version check and the error answers the hook acts on; handlers are registered
from outside. `Observer` is the `observe` handler; `Delivery` holds `deliver` and `wait` and owns the observer, since
prompts, ends and idle transitions are what move its waiters.
"""
from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import errno
import hashlib
import json
import logging
import os
import re
import socket
from collections.abc import Awaitable, Callable, Coroutine
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import SUPPORTED_PROTOCOLS, sessions
from .protocol import FRAME, clipped, utc_now
from .redact import NOT_RECORDED, RedactionError, Redactor
from .store import TERMINAL_STATES, Claim, Injected, Observation, Store, StoreWriteError

log = logging.getLogger(__name__)

Handler = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]

# Each text field is at most 64 KB, but JSON escaping can grow it several times; the default 64 KB line limit
# of asyncio streams would refuse a legitimate request.
REQUEST_LIMIT = 1 << 20
# Only the request line is timed: `wait` then holds its connection open for as long as the session idles.
READ_TIMEOUT = 5.0
PROBE_TIMEOUT = 0.3
# Messages one scrub pass takes through the filter at once: each text is a gitleaks process.
SCRUB_BATCH = 20
# Sessions whose last title the observer remembers.
TITLE_CACHE = 256


class IntakeError(Exception):
    pass


class Intake:
    def __init__(self, sock_path: Path):
        self.sock_path = Path(sock_path)
        self._handlers: dict[str, Handler] = {}
        self._held: set[str] = set()
        self._server: asyncio.AbstractServer | None = None
        self._clients: set[asyncio.StreamWriter] = set()
        self._inode: int | None = None

    def register(self, op: str, handler: Handler, *, held: bool = False) -> None:
        """`held`: the handler may wait without bound (`wait`) and is cancelled once its client has left."""
        if op in self._handlers:
            raise ValueError(f"op {op!r} already has a handler")
        self._handlers[op] = handler
        if held:
            self._held.add(op)

    def _clear_stale(self) -> None:
        if not os.path.lexists(self.sock_path):
            return
        probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        probe.settimeout(PROBE_TIMEOUT)
        try:
            probe.connect(str(self.sock_path))
        except (ConnectionRefusedError, FileNotFoundError):
            pass  # nobody listens: a file left by a mailbox that died
        except OSError as exc:
            if exc.errno != errno.ENOTSOCK:  # a timeout means a listener with a full backlog: alive
                raise IntakeError(f"{self.sock_path} cannot be probed: {exc}") from exc
        else:
            raise IntakeError(f"another mailbox answers on {self.sock_path}")
        finally:
            probe.close()
        with contextlib.suppress(FileNotFoundError):
            os.unlink(self.sock_path)

    async def start(self) -> None:
        self._clear_stale()
        # umask, not a chmod after bind alone: between bind and chmod the socket would be open to the group.
        old = os.umask(0o177)
        try:
            self._server = await asyncio.start_unix_server(self._serve, path=str(self.sock_path),
                                                           limit=REQUEST_LIMIT)
        finally:
            os.umask(old)
        os.chmod(self.sock_path, 0o600)
        self._inode = os.lstat(self.sock_path).st_ino

    async def close(self) -> None:
        server, self._server = self._server, None
        if server is None:
            return
        server.close()
        # Server.wait_closed() waits for every connection, and a `wait` connection lasts up to a day.
        for writer in list(self._clients):
            writer.close()
        await server.wait_closed()
        with contextlib.suppress(FileNotFoundError):
            if os.lstat(self.sock_path).st_ino == self._inode:  # never remove a successor's socket
                os.unlink(self.sock_path)

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._clients.add(writer)
        try:
            answer = await self._answer(reader)
            if answer is not None:
                writer.write(json.dumps(answer, ensure_ascii=False).encode("utf-8") + b"\n")
                await writer.drain()
        except ConnectionError:
            pass  # the hook ran out of its budget and left; its spool has the event
        finally:
            self._clients.discard(writer)
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()

    async def _answer(self, reader: asyncio.StreamReader) -> dict[str, Any] | None:
        try:
            line = await asyncio.wait_for(reader.readline(), READ_TIMEOUT)
        except asyncio.TimeoutError:
            return None
        except (ValueError, asyncio.LimitOverrunError):
            return {"error": "bad_request"}
        if not line:
            return None
        try:
            request = json.loads(line)
        except ValueError:  # UnicodeDecodeError included: the hook sends UTF-8 with invalid bytes replaced
            return {"error": "bad_request"}
        if not isinstance(request, dict):
            return {"error": "bad_request"}
        version = request.get("v")
        if type(version) is not int or version not in SUPPORTED_PROTOCOLS:  # `True == 1` must not pass
            return {"error": "unsupported_version"}
        op = request.get("op")
        handler = self._handlers.get(op) if isinstance(op, str) else None
        if handler is None:
            return {"error": "unknown_op"}
        try:
            if op in self._held:
                return await _while_connected(handler(request), reader)
            return await handler(request)
        except BadRequest as exc:
            log.warning("%s refused: %s", op, exc)
            return {"error": "bad_request"}
        except StoreWriteError:
            return {"error": "write_failed"}
        except Exception:
            log.exception("handler of %s failed", op)
            return {"error": "internal"}


async def _while_connected(call: Coroutine[Any, Any, dict[str, Any]],
                           reader: asyncio.StreamReader) -> dict[str, Any] | None:
    """The answer of `call`, or None once the client has left (EOF): then `call` is cancelled."""
    task = asyncio.ensure_future(call)
    gone = asyncio.ensure_future(reader.read(1))
    try:
        done, _ = await asyncio.wait((task, gone), return_when=asyncio.FIRST_COMPLETED)
    except asyncio.CancelledError:
        task.cancel()
        gone.cancel()
        raise
    if task in done:
        gone.cancel()
        return task.result()
    if not gone.cancelled():
        gone.exception()  # a reset is a departure like EOF; retrieved so asyncio does not report it
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    return None


class BadRequest(Exception):
    """A request field has the wrong type or form; the message names the field, never its value."""


def _field(request: dict[str, Any], name: str, kind: type | tuple[type, ...], *, required: bool = True) -> Any:
    value = request.get(name)
    if value is None and not required:
        return None
    if not isinstance(value, kind) or isinstance(value, bool):
        raise BadRequest(f"field {name}")
    return value


def normalize_at(value: str) -> str:
    """The hook's time in the one form every `at` of the journal has (protocol.utc_now), so strings compare."""
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        raise BadRequest("field at") from None
    if moment.tzinfo is None:
        raise BadRequest("field at has no offset")
    return moment.astimezone(timezone.utc).isoformat(timespec="milliseconds")


@dataclasses.dataclass(frozen=True)
class HookEvent:
    """One hook event, as `observe` carries it from the socket or the spool (contracts/hook-socket.md)."""

    pid: int
    proc_start: str
    event: str
    cwd: str
    at: str
    uid: str | None
    conversation: str | None
    cc_version: str | None
    title: str | None
    text: str | None
    detail: dict[str, Any]


def parse_event(request: dict[str, Any]) -> HookEvent:
    """Fields beyond the contract are ignored: an older hook still sends `account` (dropped 2026-12-20)."""
    return HookEvent(
        pid=_field(request, "pid", int),
        proc_start=_field(request, "proc_start", str),
        event=_field(request, "event", str),
        cwd=_field(request, "cwd", str),
        at=normalize_at(_field(request, "at", str)),
        uid=_field(request, "uid", str, required=False),
        conversation=_field(request, "session_id", str, required=False),
        cc_version=_field(request, "cc_version", str, required=False),
        title=_field(request, "title", str, required=False),
        text=_field(request, "text", str, required=False),
        detail=_field(request, "detail", dict, required=False) or {},
    )


async def redacted(redactor: Redactor, text: str | None, failed: str | None = NOT_RECORDED) -> str | None:
    if not text:
        return None
    try:
        return await redactor.redact(text)
    except RedactionError as exc:
        log.warning("text not recorded: %s", exc)
        return failed


# Notifications that leave a notice: the ones that stop the session until the author acts (FR-004).
_WAITING_NOTICE = {
    "permission_prompt": "ждёт разрешения",
    "elicitation_dialog": "ждёт ввода",
    "agent_needs_input": "ждёт ввода",
}
KNOWN_EVENTS = ("SessionStart", "UserPromptSubmit", "Stop", "StopFailure", "Interrupt", "Notification", "SessionEnd")
FAILED_TURN = "ход завершился сбоем"
# Start of the notice a /resume in a new process leaves; the earlier session's name follows (store.Observation).
RESUMED_NOTICE = "возобновлён разговор сессии"
# The one event after which a waiter started before it has nothing left to wake. A prompt is not one: Esc and a
# failed API call end its turn without a Stop, so the waiter from before it is the only one the session has
# (contracts/hook-socket.md §wait).
_CANCELLING = "SessionEnd"
# Prompts Claude Code (2.1.353, measured 2026-12-20) opens a turn with by itself start with one of these tags.
_NOTIFICATION = "<task-notification>"
# A background agent or command that ended: the prompt is one notification, its first child the task id.
_TASK_HEAD = _NOTIFICATION + "\n<task-id>"
_TASK_TAIL = "\n</task-notification>"
# A backgrounded subagent handing its report back. Claude Code indents every report line, so the closing tag at
# column zero is the element's own end.
_HAND_BACK_HEAD = re.compile(r'<agent-message from="[^"\n]+">\n')
_HAND_BACK_TAIL = "\n</agent-message>"
# An asyncRewake hook's exit 2: a notification, then a reminder holding this line, the waiter's frame right after
# the colon.
_WAKE_UP_LINE = re.compile(r'^Stop hook blocking error from command "[^"\n]*": ' + re.escape(FRAME) + r"$", re.M)


def injected_shape(text: str | None) -> Injected | None:
    """The wrapper of a prompt Claude Code starts a turn with by itself, None for the author's prompt.

    Anchored at both ends, so a notification the author pastes into a prompt of their own stays theirs. The hook's
    64 KB cut leaves a long agent result without its closing tag, and then the head alone decides.
    """
    if text is None:
        return None
    if _HAND_BACK_HEAD.match(text) is not None and (text.rstrip().endswith(_HAND_BACK_TAIL) or clipped(text)):
        return Injected.TASK
    if not text.startswith(_NOTIFICATION):
        return None
    if text.startswith(_TASK_HEAD) and (text.rstrip().endswith(_TASK_TAIL) or clipped(text)):
        return Injected.TASK
    return Injected.WAKE_UP if _WAKE_UP_LINE.search(text) is not None else None


class Observer:
    """The `observe` handler: one hook event becomes journal rows and a session state.

    The answer comes after redaction and the write; a hook that gave up at 300 ms has spooled the same event,
    and its uid makes the second copy a no-op. Redaction runs as a subprocess and the write in a thread, so
    connections of different sessions do not wait for each other.
    """

    def __init__(self, store: Store, redactor: Redactor, *, cancel: Callable[[int, str], None] | None = None,
                 idle: Callable[[int], None] | None = None, stranded: Callable[[], None] | None = None):
        self.store = store
        self.redactor = redactor
        # (pid, proc_start) -> (digest of the title as sent, the title filtered): the hook sends the title with
        # every event and it rarely changes. A digest, so the cache never holds a raw title that carried a secret.
        self._titles: dict[tuple[int, str], tuple[bytes, str]] = {}
        # (session, at): an end of the conversation at `at` ends the waiter started before it.
        self.cancel = cancel
        # (session): the session has just become idle, so its queue may go to its waiter.
        self.idle = idle
        # (): a session has just ended, so what was queued for it is undelivered and holds the text as sent.
        self.stranded = stranded

    def _row(self, event: str, detail: dict[str, Any], cc_version: str | None) -> tuple[str | None, str | None]:
        """(kind, prefix) of the journal row the event leaves; kind None: no row."""
        if event == "UserPromptSubmit":
            return "prompt", None
        if event == "Stop":
            return "result", None
        if event == "StopFailure":
            return "notice", FAILED_TURN
        if event == "Notification":
            label = _WAITING_NOTICE.get(detail.get("notification_type"))
            return ("notice", label) if label else (None, None)
        if event not in KNOWN_EVENTS:
            return "notice", f"формат изменился: событие {event} (Claude Code {cc_version or 'версия неизвестна'})"
        return None, None

    async def __call__(self, request: dict[str, Any]) -> dict[str, Any]:
        await self.record(parse_event(request))
        return {"ok": True}

    async def _title(self, event: HookEvent) -> str | None:
        """The title as it may be written; a repeat of the session's last title costs no gitleaks run.

        A title whose redaction failed is dropped rather than shown as the marker, and is not remembered: the
        next event tries again.
        """
        if not event.title:
            return None
        key = (event.pid, event.proc_start)
        digest = hashlib.sha256(event.title.encode("utf-8", "replace")).digest()
        known = self._titles.get(key)
        if known is not None and known[0] == digest:
            return known[1]
        clean = await redacted(self.redactor, event.title, failed=None)
        if clean is not None:
            self._titles.pop(key, None)
            self._titles[key] = (digest, clean)
            if len(self._titles) > TITLE_CACHE:
                del self._titles[next(iter(self._titles))]  # the session least recently given a new title
        return clean

    async def record(self, event: HookEvent, *, continued: Claim | None = None) -> None:
        """`continued`: the batch this Stop's deliver claimed; the turn then goes on instead of ending, and the
        result answers what was awaited before the claim (data-model.md, `sessions.awaiting_reply`)."""
        if event.uid is not None and await asyncio.to_thread(self.store.has_event, event.uid):
            return  # the spool copy of an event the socket already delivered
        kind, prefix = self._row(event.event, event.detail, event.cc_version)
        injected = injected_shape(event.text) if event.event == "UserPromptSubmit" else None
        # A finished task's notification never becomes a row, so its up to 64 KB of output costs no gitleaks run.
        written = event.text if kind and injected is not Injected.TASK else None
        body, clean_title = await asyncio.gather(redacted(self.redactor, written),
                                                 self._title(event))
        if prefix is not None:
            body = f"{prefix}: {body}" if body else prefix
        session, _ = await asyncio.to_thread(sessions.ensure_session, self.store, pid=event.pid,
                                             proc_start=event.proc_start, cwd=event.cwd, at=event.at,
                                             title=clean_title)
        source = event.detail.get("source") if event.event == "SessionStart" else None
        reason = event.detail.get("reason") if event.event == "SessionEnd" else None
        if continued is not None:
            def decide(current: str) -> str | None:
                return sessions.next_state(current, sessions.DELIVERED)
        else:
            def decide(current: str) -> str | None:
                return sessions.next_state(current, event.event, event.detail)
        observation = Observation(
            session=session.id, at=event.at, uid=event.uid, conversation=event.conversation,
            source=source if isinstance(source, str) else None,
            resumed=RESUMED_NOTICE if source == "resume" else None, end_conversation=event.event == "SessionEnd",
            kind=kind, text=body or "", title=clean_title, reset_awaiting=event.event == "UserPromptSubmit",
            injected=injected,
            take_reply=event.event == "Stop" and continued is None,
            reply_to=continued.prior if continued is not None else None,
            decide=decide, end_reason=reason if isinstance(reason, str) else None)
        observed = await asyncio.to_thread(self.store.observe, observation)
        if observed is None or not observed.current:
            return
        if self.cancel is not None and event.event == _CANCELLING:
            self.cancel(session.id, event.at)
        if self.stranded is not None and observed.after in TERMINAL_STATES and observed.before not in TERMINAL_STATES:
            self.stranded()
        if self.idle is not None and observed.after == "idle" and observed.before != "idle":
            self.idle(session.id)


@dataclasses.dataclass(eq=False)
class _Waiter:
    at: str  # the hook's time of the event that started it
    conversation: str | None
    future: asyncio.Future

    def answer(self, reply: dict[str, Any]) -> None:
        if not self.future.done():  # cancelled: its client has left
            self.future.set_result(reply)


def _batch(claim: Claim) -> dict[str, Any]:
    return {"messages": [{"id": message_id, "text": text} for message_id, text in claim.messages]}


class Delivery:
    """`deliver` and `wait` (contracts/hook-socket.md): Duet messages reach a session at the end of its turn or
    wake it when idle, each at most once (FR-008).

    Waiters live in memory, one per session (FR-024); of two the later `at` stays. A waiter stays through the
    turns that follow it and takes a batch only while its session is idle, since the claim for it requires
    `idle`: a running turn never gets an exit 2. One lock orders a waiter's start, its cancel and a claim for it,
    so a batch claimed for a waiter goes to that waiter. Writes that follow an answer (the Stop's result, the
    `from_duet` rows) run as tasks that `close()` waits for.

    The queue table holds a message's text as sent only while it is queued and, after the claim, until the filtered
    text is written: with the `from_duet` row for a delivered message, by `scrub` for the rest (FR-010).
    """

    def __init__(self, store: Store, redactor: Redactor):
        self.store = store
        self.redactor = redactor
        self.observer = Observer(store, redactor, cancel=self.cancel, idle=self.wake, stranded=self.scrub_soon)
        self._loop = asyncio.get_running_loop()
        self._lock = asyncio.Lock()
        self._scrubbing = asyncio.Lock()
        self._waiters: dict[int, _Waiter] = {}
        self._tasks: set[asyncio.Task] = set()

    @property
    def waiting(self) -> frozenset[int]:
        """Sessions with a waiter."""
        return frozenset(self._waiters)

    async def deliver(self, request: dict[str, Any]) -> dict[str, Any]:
        """The synchronous part of Stop: the answer follows the claim, the result is written after it."""
        continuing = request.get("stop_hook_active")
        if not isinstance(continuing, bool):
            raise BadRequest("field stop_hook_active")
        event = parse_event(dict(request, event="Stop", text=request.get("result_text"), detail={}))
        session, _ = await asyncio.to_thread(sessions.ensure_session, self.store, pid=event.pid,
                                             proc_start=event.proc_start, cwd=event.cwd, at=event.at)
        # A continuation already runs on a batch; its queue waits for the waiter (research.md R4).
        claim = Claim(utc_now()) if continuing else await asyncio.to_thread(sessions.claim, self.store, session.id,
                                                                            by="stop")
        self._spawn(self._after_stop(session.id, event, claim))
        return _batch(claim)

    async def _after_stop(self, session: int, event: HookEvent, claim: Claim) -> None:
        texts = asyncio.ensure_future(self._redacted(claim)) if claim.messages else None
        try:
            await self.observer.record(event, continued=claim if claim.messages else None)
        finally:
            if texts is not None:
                await self._journal(session, claim, event.conversation, await texts)

    async def wait(self, request: dict[str, Any]) -> dict[str, Any]:
        """Held until the session's queue goes to it, a newer waiter replaces it, or an end of the conversation
        cancels it.

        The hook repeats a `wait` with its original `at` after every reconnect, so the order of arrival says
        nothing about which waiter is newer; `at` does. A waiter older than the one held is not registered, nor
        one older than the end of the session's last conversation. One older than a prompt is: a turn that ends in
        Esc or an API error starts no new waiter.
        """
        pid = _field(request, "pid", int)
        proc_start = _field(request, "proc_start", str)
        cwd = _field(request, "cwd", str)
        at = normalize_at(_field(request, "at", str))
        conversation = _field(request, "session_id", str, required=False)
        session, _ = await asyncio.to_thread(sessions.ensure_session, self.store, pid=pid, proc_start=proc_start,
                                             cwd=cwd, at=at)
        if session.state in TERMINAL_STATES:
            return {"cancel": True}
        waiter = _Waiter(at, conversation, self._loop.create_future())
        async with self._lock:
            previous = self._waiters.get(session.id)
            if previous is not None and previous.at > at:
                return {"superseded": True}
            # Read under the lock: an end recorded after this read finds the waiter registered and cancels it.
            ended = await asyncio.to_thread(self.store.last_conversation_end, session.id)
            if ended is not None and at < ended:
                return {"cancel": True}
            self._waiters[session.id] = waiter
        if previous is not None:
            previous.answer({"superseded": True})
        try:
            # A task, not awaited here: a client that leaves cancels this handler, and a claim already started must
            # still end either answered and journalled or back in the queue.
            self._spawn(self._offer(session.id))
            return await waiter.future
        finally:
            if self._waiters.get(session.id) is waiter:
                del self._waiters[session.id]

    async def _offer(self, session: int) -> None:
        async with self._lock:
            waiter = self._waiters.get(session)
            if waiter is None or waiter.future.done():
                return
            claim = await asyncio.to_thread(sessions.claim, self.store, session, by="waiter")
            if not claim.messages:
                return
            if waiter.future.done():  # its client left during the claim: nobody received the batch
                if await asyncio.to_thread(self.store.unclaim, session, claim) == "undelivered":
                    self.scrub_soon()
                return
            if self._waiters.get(session) is waiter:
                del self._waiters[session]
            waiter.answer(_batch(claim))
        await self._journal(session, claim, waiter.conversation, await self._redacted(claim))

    def cancel(self, session: int, at: str) -> None:
        """Observer callback: an end of the conversation at `at` (contracts/hook-socket.md §wait)."""
        self._spawn(self._cancel(session, at))

    async def _cancel(self, session: int, at: str) -> None:
        async with self._lock:
            waiter = self._waiters.get(session)
            # A waiter started after the event belongs to the next turn: the SessionStart of /clear races the
            # SessionEnd before it.
            if waiter is None or waiter.at >= at:
                return
            del self._waiters[session]
        waiter.answer({"cancel": True})

    def wake(self, session: int) -> None:
        """Offer the queue of `session` to its waiter; any thread may call it (`send` runs in a worker)."""
        with contextlib.suppress(RuntimeError):  # the loop has closed: the mailbox is stopping
            self._loop.call_soon_threadsafe(self._spawn_offer, session)

    def _spawn_offer(self, session: int) -> None:
        self._spawn(self._offer(session))

    async def _clean(self, text: str) -> str:
        """The text for the journal and the queue table: filtered, the marker when the filter failed, and empty
        for an empty message (`redacted` answers None there)."""
        return await redacted(self.redactor, text) or ""

    async def _redacted(self, claim: Claim) -> list[tuple[int, str]]:
        texts = await asyncio.gather(*(self._clean(text) for _, text in claim.messages))
        return [(message, text) for (message, _), text in zip(claim.messages, texts)]

    async def _journal(self, session: int, claim: Claim, conversation: str | None,
                       messages: list[tuple[int, str]]) -> None:
        await asyncio.to_thread(self.store.add_from_duet, session, at=claim.at, conversation=conversation,
                                messages=messages)
        if messages:  # the queue rows have just lost the text as sent: the WAL still holds it
            await asyncio.to_thread(self.store.checkpoint)

    def scrub_soon(self) -> None:
        """Start a `scrub` pass; any thread may call it (the liveness check runs in a worker)."""
        with contextlib.suppress(RuntimeError):  # the loop has closed: the mailbox is stopping
            self._loop.call_soon_threadsafe(self._spawn_scrub)

    def _spawn_scrub(self) -> None:
        self._spawn(self.scrub())

    async def scrub(self) -> None:
        """Replace the text as sent with the filtered one in every message past `queued` that still holds it.

        A delivered batch gets its filtered text with its `from_duet` rows; what this pass is for is everything
        no journal write follows: the queue of a session that ended or was lost, a batch whose journal write never
        came (the mailbox stopped between the claim and it), and the messages of a database from before the column.
        """
        async with self._scrubbing:
            cut = 0
            try:
                while pending := await asyncio.to_thread(self.store.unredacted, SCRUB_BATCH):
                    texts = await asyncio.gather(*(self._clean(text) for _, text in pending))
                    cut += await asyncio.to_thread(self.store.set_redacted,
                                                   [(message, text) for (message, _), text in zip(pending, texts)])
            finally:
                if cut:  # the text as sent stays in the WAL after the UPDATE that replaced it
                    await asyncio.to_thread(self.store.checkpoint)

    def _spawn(self, coro: Coroutine[Any, Any, None]) -> None:
        task = self._loop.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._settled)

    def _settled(self, task: asyncio.Task) -> None:
        self._tasks.discard(task)
        if task.cancelled():
            return
        error = task.exception()
        if isinstance(error, StoreWriteError):
            log.warning("delivery write failed after the answer: %s", error)  # status.write_error carries it too
        elif error is not None:
            log.error("delivery task failed", exc_info=error)

    async def settle(self) -> None:
        """Wait until the writes that follow answers are done, those they start included."""
        await asyncio.sleep(0)  # a wake from a worker thread is still a scheduled callback
        while self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)
            await asyncio.sleep(0)

    async def close(self) -> None:
        await self.settle()
