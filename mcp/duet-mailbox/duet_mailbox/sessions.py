"""Sessions as Duet sees them: one Claude Code process each (data-model.md §sessions, §State transitions).

The policy lives here — names, the transition table, liveness; every write goes through Store.
"""
from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable, Iterator, Mapping
from typing import Any

from .protocol import ProcessCheckError, proc_start as ps_proc_start, same_start, utc_now
from .store import TERMINAL_STATES, Claim, SessionRow, Store

log = logging.getLogger(__name__)

# Not a hook event: the mailbox handed a Duet message to an idle session, which starts a turn (T029).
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


def ensure_session(store: Store, *, pid: int, proc_start: str, cwd: str, at: str, title: str | None = None,
                   account: str | None = None) -> tuple[SessionRow, bool]:
    proc_start = " ".join(proc_start.split())
    return store.ensure_session(pid=pid, proc_start=proc_start, cwd=cwd, at=at, title=title, account=account,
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


def apply_event(store: Store, session: int, event: str, detail: Mapping[str, Any] | None,
                at: str) -> tuple[str, str]:
    """Persist the transition `event` causes; (before, after)."""
    reason = (detail or {}).get("reason") if event == "SessionEnd" else None
    return store.transition(session, lambda current: next_state(current, event, detail), at=at,
                            end_reason=reason if isinstance(reason, str) else None)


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
