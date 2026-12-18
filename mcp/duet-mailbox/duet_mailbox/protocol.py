"""What hook.py and the mailbox must agree on byte for byte: text limit, timestamp form, process start time.

Python 3.9, stdlib only: hook.py imports it under the system interpreter (ADR-012).
"""
import math
import subprocess
from datetime import datetime, timezone
from typing import Optional

MAX_TEXT_BYTES = 64 * 1024
# Absolute path and the C locale: a session started from an IDE runs hooks with a cut-down PATH (FR-012), and
# `lstart` is printed in the locale's language.
PS = "/bin/ps"
PS_ENV = {"LC_ALL": "C"}
PS_TIMEOUT = 2.0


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


def utc_now() -> str:
    """ISO 8601 in UTC with milliseconds: one form on both sides, so `at` strings compare as times."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def clip_text(text: str, limit: int = MAX_TEXT_BYTES) -> str:
    """`text` within `limit` UTF-8 bytes marker included, cut on a character boundary (FR-032)."""
    data = text.encode("utf-8", "replace")  # a lone surrogate from a JSON escape has no UTF-8 form
    if len(data) <= limit:
        return data.decode("utf-8")
    marker = f"\n[усечено: исходно {math.ceil(len(data) / 1024)} КБ]"
    room = limit - len(marker.encode("utf-8"))
    return data[:room].decode("utf-8", "ignore") + marker
