"""What hook.py and the mailbox must agree on byte for byte: text limit, timestamp form, process start time, spool.

Python 3.9, stdlib only: hook.py imports it under the system interpreter (ADR-012).
"""
import math
import os
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

MAX_TEXT_BYTES = 64 * 1024
SPOOL_ROTATE_BYTES = 512 * 1024
# Absolute path and the C locale: a session started from an IDE runs hooks with a cut-down PATH (FR-012), and
# `lstart` is printed in the locale's language. TZ=UTC because `lstart` is local time with no offset: a change of
# the system zone must not give a live process another start time, and with it another session.
PS = "/bin/ps"
PS_ENV = {"LC_ALL": "C", "TZ": "UTC"}
PS_TIMEOUT = 2.0
# One origin frame for both paths into the session (FR-008, research.md R4); the mailbox finds it again in the
# prompt a waiter's exit 2 opens the next turn with (contracts/hook-socket.md §wait).
FRAME = "Сообщение автора через Duet:"


class ProcessCheckError(Exception):
    """ps itself failed: says nothing about whether the process lives."""


def proc_start(pid: int) -> Optional[str]:
    """Start time of `pid` as `ps -o lstart=` prints it, whitespace collapsed; None when no such process runs.

    The pair (pid, start time) identifies a Claude Code process: a reused pid comes with another start time.
    """
    try:
        proc = subprocess.run([PS, "-o", "lstart=", "-p", str(int(pid))], stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, env=PS_ENV, timeout=PS_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ProcessCheckError(f"{PS}: {exc.__class__.__name__}") from None
    words = proc.stdout.decode("ascii", "replace").split()
    if words:
        return " ".join(words)
    # A missing pid is exit 1 with nothing on either stream; anything on stderr is ps failing.
    if proc.returncode == 1 and not proc.stderr.strip():
        return None
    raise ProcessCheckError(f"{PS} -p {pid}: exit {proc.returncode}")


def same_start(left: Optional[str], right: Optional[str]) -> bool:
    return left is not None and right is not None and left.split() == right.split()


# --- spool (data-model.md §Spool) ----------------------------------------------------------------------------
# Files of one session share the stem `<pid>-<start>`: `.jsonl` is written, `.1` is the rotated older half,
# `.lost` counts the lines a rotation overwrote.


def spool_stem(pid: int, start: str) -> str:
    try:
        stamp = time.strftime("%Y%m%dT%H%M%S", time.strptime(" ".join(start.split()), "%a %b %d %H:%M:%S %Y"))
    except ValueError:
        stamp = re.sub(r"[^0-9A-Za-z]+", "-", start).strip("-")
    return f"{int(pid)}-{stamp}"


def add_lost(path: Path, count: int) -> None:
    """One appended line per rotation: two hooks of a session never rewrite each other's count."""
    fd = os.open(str(path), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, f"{int(count)}\n".encode("ascii"))
    finally:
        os.close(fd)


def lost_count(path: Path) -> int:
    try:
        lines = Path(path).read_bytes().split(b"\n")
    except FileNotFoundError:
        return 0
    return sum(int(line) for line in lines if line.strip().isdigit())


def utc_now() -> str:
    """ISO 8601 in UTC with milliseconds: one form on both sides, so `at` strings compare as times."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


CLIP_MARK = "\n[усечено: исходно {} КБ]"
_CLIPPED = re.compile(re.escape(CLIP_MARK).replace(re.escape("{}"), r"\d+") + r"\Z")


def clipped(text: str) -> bool:
    """`text` ends with the marker `clip_text` leaves, so whatever followed the cut is gone."""
    return _CLIPPED.search(text) is not None


def clip_text(text: str, limit: int = MAX_TEXT_BYTES) -> str:
    """`text` within `limit` UTF-8 bytes marker included, cut between words (FR-032, FR-010).

    The hook cuts before the mailbox redacts, and a rule or an exact value cannot match half a secret. So the word
    the limit falls inside goes whole, and a text with no whitespace in its head keeps none of it.
    """
    data = text.encode("utf-8", "replace")  # a lone surrogate from a JSON escape has no UTF-8 form
    if len(data) <= limit:
        return data.decode("utf-8")
    marker = CLIP_MARK.format(math.ceil(len(data) / 1024))
    room = max(limit - len(marker.encode("utf-8")), 0)
    head = data[:room].decode("utf-8", "ignore")
    # A cut inside a multi-byte character leaves the word incomplete, whatever follows the dropped bytes.
    inside_character = data[room] & 0xC0 == 0x80
    following = "" if inside_character else data[room:room + 4].decode("utf-8", "ignore")[:1]
    if not (head[-1:].isspace() or following.isspace()):
        last_word = re.search(r"\s\S*\Z", head)
        head = head[:last_word.start()] if last_word else ""
    return head + marker
