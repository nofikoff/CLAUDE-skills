"""Unix socket the hooks talk to: one JSON line in, one JSON line out (contracts/hook-socket.md).

Handlers of `observe`, `deliver` and `wait` are registered from outside; this module owns framing, the protocol
version check and the error answers the hook acts on.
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
from pathlib import Path
from typing import Any

from . import SUPPORTED_PROTOCOLS
from .store import StoreWriteError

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
        except StoreWriteError:
            return {"error": "write_failed"}
        except Exception:
            log.exception("handler of %s failed", op)
            return {"error": "internal"}
