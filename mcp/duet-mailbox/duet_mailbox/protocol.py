"""What hook.py and the mailbox must agree on byte for byte: text limit, timestamp form.

Python 3.9, stdlib only: hook.py imports it under the system interpreter (ADR-012).
"""
import math
from datetime import datetime, timezone

MAX_TEXT_BYTES = 64 * 1024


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
