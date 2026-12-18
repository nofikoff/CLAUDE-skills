#!/usr/bin/env python3
"""Wall-clock span of a bundle or a run, in the machine's local time.

Usage:  span.py <start ISO 8601> [<end ISO 8601>]
        End defaults to now. Prints `2026-10-17 14:05–15:40 (1h35m)`; the end carries its
        date only when it falls on another day than the start.

The state file stores UTC (`...Z`); the plan line is read by a person, so it is local time.
Python 3.9's fromisoformat rejects the `Z` suffix, hence the replace.
"""
import sys
from datetime import datetime


def parse(s):
    at = datetime.fromisoformat(s.replace("Z", "+00:00"))
    # A naive value would silently read as local time and shift the span by the offset.
    if at.tzinfo is None:
        raise ValueError(f"timestamp without a timezone: {s}")
    return at.astimezone()


def span(start, end):
    minutes = int((end - start).total_seconds() // 60)
    tail = f"{end:%H:%M}" if end.date() == start.date() else f"{end:%Y-%m-%d %H:%M}"
    return f"{start:%Y-%m-%d %H:%M}–{tail} ({minutes // 60}h{minutes % 60:02d}m)"


def main(argv):
    if len(argv) not in (2, 3):
        print("usage: span.py <start ISO 8601> [<end ISO 8601>]", file=sys.stderr)
        return 2
    try:
        start = parse(argv[1])
        end = parse(argv[2]) if len(argv) == 3 else datetime.now().astimezone()
    except ValueError as e:
        print(f"span.py: {e}", file=sys.stderr)
        return 2
    if end < start:
        print(f"span.py: end {argv[2] if len(argv) == 3 else 'now'} precedes start {argv[1]}", file=sys.stderr)
        return 2
    print(span(start, end))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
