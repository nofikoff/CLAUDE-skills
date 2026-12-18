#!/usr/bin/env python3
"""UserPromptSubmit hook: prints what `usage.py line` decides for this session, within a 1 s budget.

Any failure or overrun ends in an empty stdout and exit 0, so the author's message is never held,
and leaves one line in usage/hook-errors.log, which the harness self-test reads. Runs on the
system python 3.9 (ADR-012).
"""
import json
import os
import signal
import sys
import time
import traceback

BUDGET_SECONDS = 0.95
ERROR_LOG_LIMIT = 64 * 1024


class Overrun(Exception):
    pass


def on_alarm(signum, frame):
    raise Overrun("budget of %.2f s exceeded" % BUDGET_SECONDS)


def error_log_path():
    # Computed here, not taken from usage.py: a usage.py that fails to import must still be logged.
    base = os.environ.get("USAGE_DIR") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "usage")
    return os.path.join(base, "hook-errors.log")


def note_failure(exc):
    try:
        path = error_log_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        frames = traceback.extract_tb(exc.__traceback__)
        where = "%s:%d" % (os.path.basename(frames[-1].filename), frames[-1].lineno) if frames else "?"
        entry = "%s %s at %s: %s\n" % (time.strftime("%Y-%m-%dT%H:%M:%S"), exc.__class__.__name__, where, exc)
        mode = "w" if os.path.exists(path) and os.path.getsize(path) > ERROR_LOG_LIMIT else "a"
        with open(path, mode, encoding="utf-8") as fh:
            fh.write(entry)
    except Exception:  # noqa: BLE001 — logging must not become the failure
        pass


def main():
    signal.signal(signal.SIGALRM, on_alarm)
    signal.setitimer(signal.ITIMER_REAL, BUDGET_SECONDS)
    try:
        # `python3 -I` leaves the script's own directory off sys.path.
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import usage

        hook_input = json.loads(sys.stdin.read() or "{}")
        session = hook_input.get("session_id") if isinstance(hook_input, dict) else None
        if not isinstance(session, str) or not usage.SESSION_RE.fullmatch(session):
            return 0
        out, commit = usage.line(session)
        signal.setitimer(signal.ITIMER_REAL, 0)
        if out is not None:
            sys.stdout.write(json.dumps(out, ensure_ascii=False))
            sys.stdout.flush()
        commit()
    except Exception as exc:  # noqa: BLE001 — the message must go through whatever broke here
        note_failure(exc)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
    return 0


if __name__ == "__main__":
    try:
        main()
    except BaseException:  # noqa: BLE001 — the one-shot alarm can still land in main's finally
        pass
    sys.exit(0)
