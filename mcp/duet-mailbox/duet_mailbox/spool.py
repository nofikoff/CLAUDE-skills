"""Intake of the spool: events hooks kept while the mailbox was down or late (data-model.md §Spool, FR-013).

A pass renames every spool file to `<file>.taking-<time>` before reading it, so lines a hook appends meanwhile go
to a new file and wait for the next pass. Lines go through the `observe` handler of the socket, `at` included;
the uid a hook gives each event makes a line the socket already delivered a no-op. A file is removed once every
line in it is accepted; a failed write leaves it for the next pass.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import SUPPORTED_PROTOCOLS
from .intake import BadRequest
from .protocol import lost_count, spool_stem, utc_now
from .store import Store, StoreWriteError

log = logging.getLogger(__name__)

TAKING = ".taking-"
# Order of a session's files within one pass: the rotated older half, the current file, then the count of what
# rotation dropped, which names a session the first two may have just created.
_ORDER = {"1": 0, "jsonl": 1, "lost": 2}

Observe = Callable[[dict[str, Any]], Awaitable[Any]]


def _events(count: int) -> str:
    if count % 10 == 1 and count % 100 != 11:
        return "событие"
    if count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14):
        return "события"
    return "событий"


def _parts(name: str) -> tuple[str, str, str] | None:
    """(stem, kind, taken-at stamp) of a taken file's name; None for any other name."""
    original, sep, stamp = name.partition(TAKING)
    stem, _, kind = original.rpartition(".")
    if not sep or not stem or kind not in _ORDER:
        return None
    return stem, kind, stamp


class SpoolIntake:
    def __init__(self, directory: Path, observe: Observe, store: Store):
        self.directory = Path(directory)
        self.observe = observe
        self.store = store

    def _claim(self) -> dict[str, list[Path]]:
        """Rename what hooks wrote to taken names; every taken file by stem, leftovers of an earlier pass first."""
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
        try:
            names = os.listdir(self.directory)
        except FileNotFoundError:
            return {}
        for name in names:
            stem, _, kind = name.rpartition(".")
            if stem and kind in _ORDER and TAKING not in name:
                try:
                    os.replace(self.directory / name, self.directory / f"{name}{TAKING}{stamp}")
                except FileNotFoundError:
                    pass  # a hook rotated it away a moment ago; its successor comes in the next pass
        taken: dict[str, list[tuple[tuple[str, int], Path]]] = {}
        for name in os.listdir(self.directory):
            parts = _parts(name)
            if parts is not None:
                stem, kind, when = parts
                taken.setdefault(stem, []).append(((when, _ORDER[kind]), self.directory / name))
        return {stem: [path for _, path in sorted(files)] for stem, files in taken.items()}

    async def take(self) -> int:
        """One pass over the spool; the number of events accepted."""
        taken = await asyncio.to_thread(self._claim)
        # Sessions are independent, so they go in parallel; within one, events keep their order.
        counts = await asyncio.gather(*(self._take_session(stem, files) for stem, files in taken.items()))
        return sum(counts)

    async def _take_session(self, stem: str, files: list[Path]) -> int:
        accepted = 0
        for path in files:
            try:
                if path.name.partition(TAKING)[0].endswith(".lost"):
                    await self._take_lost(stem, path)
                else:
                    accepted += await self._take_events(stem, path)
            except StoreWriteError as exc:
                log.warning("spool %s left for the next pass: %s", path.name, exc)
                break  # the files after it are newer events of the same session
            await asyncio.to_thread(path.unlink)
        return accepted

    async def _take_events(self, stem: str, path: Path) -> int:
        lines = (await asyncio.to_thread(path.read_bytes)).split(b"\n")
        accepted = malformed = 0
        # The last piece is empty when the file ends with a newline; a crash mid-write leaves a cut line there.
        for raw in lines[:-1] + ([lines[-1]] if lines[-1].strip() else []):
            if not raw.strip():
                continue
            request = self._request(raw)
            if request is None:
                malformed += 1
                continue
            try:
                await self.observe(request)
            except BadRequest:
                malformed += 1
                continue
            except StoreWriteError:
                raise  # the file stays for the next pass, whole
            except Exception as exc:
                # A line the observer cannot take must not block the session's spool for good: it is counted like
                # an unparseable one. Only the class is logged, since the message of an error may quote the line.
                log.warning("spool line of %s failed in the observer: %s", path.name, exc.__class__.__name__)
                malformed += 1
                continue
            accepted += 1
        if malformed:
            # Counted, never quoted: a line that failed to parse may still hold a secret.
            await self._notice(stem, f"не разобрано отложенных событий: {malformed} (файл {path.name})")
        return accepted

    @staticmethod
    def _request(raw: bytes) -> dict[str, Any] | None:
        try:
            request = json.loads(raw.decode("utf-8", "replace"))
        except ValueError:
            return None
        if not isinstance(request, dict) or request.get("op") != "observe":
            return None
        version = request.get("v")
        if type(version) is not int or version not in SUPPORTED_PROTOCOLS:
            return None
        return request

    async def _take_lost(self, stem: str, path: Path) -> None:
        count = await asyncio.to_thread(lost_count, path)
        if count:
            await self._notice(stem, f"потеряно {count} {_events(count)}: отложенных событий сессии набралось "
                                     "больше 1 МБ, старейшие отброшены")

    async def _notice(self, stem: str, text: str) -> None:
        session = await asyncio.to_thread(self._session_of, stem)
        await asyncio.to_thread(self.store.add_notice, text, session=session, at=utc_now())

    def _session_of(self, stem: str) -> int | None:
        """The session whose spool files carry `stem`; None when none of its events ever arrived."""
        pid, _, _ = stem.partition("-")
        if not pid.isdigit():
            return None
        with self.store.reading() as conn:
            rows = conn.execute("SELECT id, proc_start FROM sessions WHERE pid = ? ORDER BY id DESC",
                                (int(pid),)).fetchall()
        return next((session for session, start in rows if spool_stem(int(pid), start) == stem), None)
