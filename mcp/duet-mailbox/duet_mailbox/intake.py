"""Unix socket the hooks talk to: one JSON line in, one JSON line out (contracts/hook-socket.md).

`Intake` owns framing, the protocol version check and the error answers the hook acts on; handlers of `observe`,
`deliver` and `wait` are registered from outside. `Observer` is the `observe` handler.
"""
from __future__ import annotations

import asyncio
import contextlib
import errno
import json
import logging
import os
import socket
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import SUPPORTED_PROTOCOLS, sessions
from .redact import NOT_RECORDED, RedactionError, Redactor
from .store import Observation, Store, StoreWriteError

log = logging.getLogger(__name__)

Handler = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]

# Each text field is at most 64 KB, but JSON escaping can grow it several times; the default 64 KB line limit
# of asyncio streams would refuse a legitimate request.
REQUEST_LIMIT = 1 << 20
# Only the request line is timed: `wait` then holds its connection open for as long as the session idles.
READ_TIMEOUT = 5.0
PROBE_TIMEOUT = 0.3


class IntakeError(Exception):
    pass


class Intake:
    def __init__(self, sock_path: Path):
        self.sock_path = Path(sock_path)
        self._handlers: dict[str, Handler] = {}
        self._server: asyncio.AbstractServer | None = None
        self._clients: set[asyncio.StreamWriter] = set()
        self._inode: int | None = None

    def register(self, op: str, handler: Handler) -> None:
        if op in self._handlers:
            raise ValueError(f"op {op!r} already has a handler")
        self._handlers[op] = handler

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
            return await handler(request)
        except BadRequest as exc:
            log.warning("%s refused: %s", op, exc)
            return {"error": "bad_request"}
        except StoreWriteError:
            return {"error": "write_failed"}
        except Exception:
            log.exception("handler of %s failed", op)
            return {"error": "internal"}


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


# Notifications that leave a notice: the ones that stop the session until the author acts (FR-004).
_WAITING_NOTICE = {
    "permission_prompt": "ждёт разрешения",
    "elicitation_dialog": "ждёт ввода",
    "agent_needs_input": "ждёт ввода",
}
KNOWN_EVENTS = ("SessionStart", "UserPromptSubmit", "Stop", "StopFailure", "Interrupt", "Notification", "SessionEnd")
FAILED_TURN = "ход завершился сбоем"


class Observer:
    """The `observe` handler: one hook event becomes journal rows and a session state (tasks.md T014).

    The answer comes after redaction and the write; a hook that gave up at 300 ms has spooled the same event,
    and its uid makes the second copy a no-op. Redaction runs as a subprocess and the write in a thread, so
    connections of different sessions do not wait for each other.
    """

    def __init__(self, store: Store, redactor: Redactor, *, cancel: Callable[[int], None] | None = None):
        self.store = store
        self.redactor = redactor
        # Ends the delivery waiter of a session when the author starts a turn or the conversation ends (T029).
        self.cancel = cancel

    async def _redacted(self, text: str | None, failed: str | None = NOT_RECORDED) -> str | None:
        if not text:
            return None
        try:
            return await self.redactor.redact(text)
        except RedactionError as exc:
            log.warning("text not recorded: %s", exc)
            return failed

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
        pid = _field(request, "pid", int)
        proc_start = _field(request, "proc_start", str)
        event = _field(request, "event", str)
        cwd = _field(request, "cwd", str)
        at = normalize_at(_field(request, "at", str))
        uid = _field(request, "uid", str, required=False)
        conversation = _field(request, "session_id", str, required=False)
        cc_version = _field(request, "cc_version", str, required=False)
        account = _field(request, "account", str, required=False)
        title = _field(request, "title", str, required=False)
        text = _field(request, "text", str, required=False)
        detail = _field(request, "detail", dict, required=False) or {}

        if uid is not None and await asyncio.to_thread(self.store.has_event, uid):
            return {"ok": True}  # the spool copy of an event the socket already delivered
        kind, prefix = self._row(event, detail, cc_version)
        # A title whose redaction failed is dropped rather than shown as the marker.
        body, clean_title = await asyncio.gather(self._redacted(text if kind else None),
                                                 self._redacted(title, failed=None))
        if prefix is not None:
            body = f"{prefix}: {body}" if body else prefix
        session, _ = await asyncio.to_thread(sessions.ensure_session, self.store, pid=pid, proc_start=proc_start,
                                             cwd=cwd, at=at, title=clean_title, account=account)
        source = detail.get("source") if event == "SessionStart" else None
        reason = detail.get("reason") if event == "SessionEnd" else None
        observation = Observation(
            session=session.id, at=at, uid=uid, conversation=conversation,
            source=source if isinstance(source, str) else None, end_conversation=event == "SessionEnd", kind=kind,
            text=body or "", title=clean_title, reset_awaiting=event == "UserPromptSubmit",
            decide=lambda current: sessions.next_state(current, event, detail),
            end_reason=reason if isinstance(reason, str) else None)
        observed = await asyncio.to_thread(self.store.observe, observation)
        if (observed is not None and observed.current and self.cancel is not None
                and event in ("UserPromptSubmit", "SessionEnd")):
            self.cancel(session.id)
        return {"ok": True}
