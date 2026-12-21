"""Sessions as Duet sees them: one Claude Code process each (data-model.md §sessions, §State transitions).

The policy lives here — names, the transition table, liveness; every write goes through Store.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .protocol import PS, PS_ENV, PS_TIMEOUT, ProcessCheckError, proc_start as ps_proc_start, same_start, utc_now
from .store import TERMINAL_STATES, Claim, SessionRow, Store

log = logging.getLogger(__name__)

LSOF = "/usr/sbin/lsof"
_PRINT_FLAG = re.compile(r"(?:^|\s)(?:-p|--print)(?:\s|=|$)")

# Not a hook event: the mailbox handed a Duet message to an idle session, which starts a turn.
DELIVERED = "Delivered"
_TURN = ("working", "waiting_permission", "waiting_input")
_NOTIFICATION_STATES = {
    "permission_prompt": "waiting_permission",
    "elicitation_dialog": "waiting_input",
    "agent_needs_input": "waiting_input",
}
# /clear and /resume end a conversation inside the process, not the session (FR-025).
_CONVERSATION_ONLY = ("clear", "resume")


def name_candidates(cwd: str, pid: int, proc_start: str) -> Iterator[str]:
    """`<basename cwd>-<3 hex>`, then the next 3 hex of the same digest on a collision (FR-027)."""
    base = cwd.rstrip("/").rsplit("/", 1)[-1] or "session"
    digest = hashlib.sha1(f"{pid}:{proc_start}".encode()).hexdigest()
    for offset in range(0, len(digest) - 2, 3):
        yield f"{base}-{digest[offset:offset + 3]}"
    yield f"{base}-{digest}"


def ensure_session(store: Store, *, pid: int, proc_start: str, cwd: str, at: str,
                   title: str | None = None) -> tuple[SessionRow, bool]:
    proc_start = " ".join(proc_start.split())
    return store.ensure_session(pid=pid, proc_start=proc_start, cwd=cwd, at=at, title=title,
                                names=name_candidates(cwd, pid, proc_start))


def next_state(current: str, event: str, detail: Mapping[str, Any] | None = None) -> str | None:
    """State after `event`, or None when it stays; terminal states never change."""
    if current in TERMINAL_STATES:
        return None
    detail = detail or {}
    if event == "SessionStart":
        target = "idle"
    elif event == "SessionEnd":
        target = None if detail.get("reason") in _CONVERSATION_ONLY else "ended"
    elif event in ("UserPromptSubmit", DELIVERED):
        target = "working"
    elif event in ("Stop", "StopFailure", "Interrupt"):
        target = "idle" if current in _TURN else None
    elif event == "Notification" and current in _TURN:
        target = _NOTIFICATION_STATES.get(detail.get("notification_type"))
    else:
        target = None
    return target if target != current else None


def claim(store: Store, session: int, *, by: str, at: str | None = None) -> Claim:
    """Take the queue of `session` for one batch (contracts/hook-socket.md §Claim semantics).

    `stop`: the deliver of a Stop, while the turn still runs; the Stop's own result then keeps the turn going.
    `waiter`: only an idle session, which the batch wakes into a turn.
    """
    at = at or utc_now()
    if by == "waiter":
        return store.claim(session, by=by, at=at, only_in="idle",
                           decide=lambda current: next_state(current, DELIVERED))
    return store.claim(session, by=by, at=at)


@dataclass(frozen=True)
class Running:
    """A live Claude Code process of the author's, as ps and its session file describe it."""
    pid: int
    proc_start: str
    cwd: str
    title: str | None
    updated_at: str | None


def claude_pids() -> dict[int, str]:
    """{pid: tty} of every process named `claude`; `??` is a process without a terminal."""
    try:
        proc = subprocess.run([PS, "-axo", "pid=,tty=,comm="], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              env=PS_ENV, timeout=PS_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ProcessCheckError(f"{PS}: {exc.__class__.__name__}") from None
    found = {}
    for line in proc.stdout.decode("utf-8", "replace").splitlines():
        fields = line.split(None, 2)
        # comm is a bare name when started through PATH and the full path otherwise, spaces included.
        if len(fields) == 3 and fields[0].isdigit() and os.path.basename(fields[2].strip()) == "claude":
            found[int(fields[0])] = fields[1]
    return found


def _args_of(pid: int) -> str:
    proc = subprocess.run([PS, "-o", "args=", "-p", str(pid)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          env=PS_ENV, timeout=PS_TIMEOUT)
    return proc.stdout.decode("utf-8", "replace").strip()


def _cwd_of(pid: int) -> str | None:
    proc = subprocess.run([LSOF, "-a", "-p", str(pid), "-d", "cwd", "-Fn"], stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, env=PS_ENV, timeout=PS_TIMEOUT)
    return next((line[1:] for line in proc.stdout.decode("utf-8", "replace").splitlines()
                 if line.startswith("n/")), None)


def _session_file(sessions_dir: Path, pid: int, start: str) -> dict[str, Any] | None:
    """`<config dir>/sessions/<pid>.json` when it describes this very process; the format is undocumented
    (docs/techdebt 2026-12-20), so anything unexpected is no file and the process answers for itself."""
    try:
        data = json.loads((sessions_dir / f"{pid}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not same_start(data.get("procStart"), start):
        return None
    return data


def _iso_ms(epoch_ms: Any) -> str | None:
    if not isinstance(epoch_ms, (int, float)) or isinstance(epoch_ms, bool):
        return None
    return datetime.fromtimestamp(epoch_ms / 1000, timezone.utc).isoformat(timespec="milliseconds")


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def scan_processes(sessions_dir: Path, *, claude_pids: Callable[[], Mapping[int, str]] = claude_pids,
                   proc_start: Callable[[int], str | None] = ps_proc_start,
                   args_of: Callable[[int], str] = _args_of,
                   cwd_of: Callable[[int], str | None] = _cwd_of) -> list[Running]:
    """The author's live interactive sessions among the processes (FR-033), filtered as hooks are (FR-019).

    The session file decides when it describes the process: `kind` interactive, an entrypoint other than `sdk-*`.
    Without it the process must have a terminal and no `-p`/`--print`, and its cwd comes from lsof.
    """
    found = []
    for pid, tty in sorted(claude_pids().items()):
        try:
            start = proc_start(pid)
            if start is None:
                continue
            data = _session_file(sessions_dir, pid, start)
            if data is not None:
                entry = data.get("entrypoint")
                if data.get("kind") != "interactive" or (isinstance(entry, str) and entry.startswith("sdk-")):
                    continue
                cwd, title, updated = _text(data.get("cwd")) or cwd_of(pid), _text(data.get("name")), \
                    _iso_ms(data.get("updatedAt"))
            else:
                if tty in ("??", "-", "") or _PRINT_FLAG.search(args_of(pid)):
                    continue
                cwd, title, updated = cwd_of(pid), None, None
        except (OSError, subprocess.SubprocessError, ProcessCheckError) as exc:
            log.warning("process %s not scanned: %s", pid, exc)
            continue
        if cwd:
            found.append(Running(pid=pid, proc_start=" ".join(start.split()), cwd=cwd, title=title,
                                 updated_at=updated))
    return found


def discover(store: Store, running: Iterable[Running], *, at: str | None = None) -> list[int]:
    """Create the sessions of live processes the journal has never heard of; the ids created.

    A known session keeps its row: its name may not change (FR-027), and its hooks already keep it current.
    """
    at = at or utc_now()
    created = []
    for process in running:
        row, new = ensure_session(store, pid=process.pid, proc_start=process.proc_start, cwd=process.cwd,
                                  at=process.updated_at or at, title=process.title)
        if new:
            created.append(row.id)
    return created


def check_liveness(store: Store, *, at: str | None = None,
                   proc_start: Callable[[int], str | None] = ps_proc_start) -> list[int]:
    """Mark `lost` every live session whose process is gone or whose pid now runs another process (FR-004).

    A failing ps leaves the session as it is: an unknown answer must not end a session.
    """
    at = at or utc_now()
    lost = []
    for session in store.live_sessions():
        try:
            current = proc_start(session.pid)
        except ProcessCheckError as exc:
            log.warning("liveness of %s not checked: %s", session.name, exc)
            continue
        if same_start(current, session.proc_start):
            continue
        before, after = store.transition(
            session.id, lambda state: None if state in TERMINAL_STATES else "lost", at=at, activity=False)
        if before != after:
            lost.append(session.id)
    return lost
