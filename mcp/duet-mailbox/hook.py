#!/usr/bin/env python3
"""Claude Code hook of the Duet mailbox: `python3 -I hook.py observe|deliver|wait` (contracts/settings-hooks.md).

It never fails the session (FR-012): every exception but SystemExit becomes a line of logs/hook.log and exit 0.
A mailbox that is down or late costs at most the budgets of contracts/hook-socket.md, and the event goes to
the spool instead (data-model.md §Spool). Python 3.9, stdlib only (ADR-012).
"""
import json
import os
import socket
import subprocess
import sys
import time
import traceback
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
CONNECT_BUDGET = 0.3
REPLY_BUDGET = {"observe": 0.3, "deliver": 1.5}
ANCESTOR_DEPTH = 64
LOG_LIMIT = 64 * 1024
# Which input field carries the text and the detail; the first present wins, whatever the event, so an event
# Claude Code adds later still arrives with its known fields (FR-022).
TEXT_FIELDS = ("prompt", "last_assistant_message", "message")
DETAIL_FIELDS = ("source", "reason", "notification_type")
LATER = ("deliver", "wait")  # T031; registered from the start, so they must already exit 0 quietly
# Answers after which the event goes to the spool. The mailbox drops a repeated uid, so spooling an event it
# may already hold costs nothing, while a lost one is gone.
SPOOL_ON = ("write_failed", "internal")


class HookError(Exception):
    pass


def state_home(environ):
    # Computed here, not taken from duet_mailbox.config: a package that fails to import must still be logged.
    return environ.get("DUET_MAILBOX_HOME") or os.path.join(os.path.expanduser("~"), ".claude", "duet-mailbox")


def note(environ, op, message):
    try:
        home = state_home(environ)
        if not os.path.isdir(home):
            return
        logs = os.path.join(home, "logs")
        os.makedirs(logs, mode=0o700, exist_ok=True)
        path = os.path.join(logs, "hook.log")
        try:
            restart = os.path.getsize(path) > LOG_LIMIT
        except OSError:
            restart = False
        flags = os.O_WRONLY | os.O_CREAT | (os.O_TRUNC if restart else os.O_APPEND)
        fd = os.open(path, flags, 0o600)
        try:
            os.write(fd, ("%s %s %s\n" % (time.strftime("%Y-%m-%dT%H:%M:%S"), op or "-", message)).encode("utf-8"))
        finally:
            os.close(fd)
    except Exception:  # noqa: BLE001 — logging must not become the failure
        pass


def note_failure(environ, op, exc):
    frames = traceback.extract_tb(exc.__traceback__)
    where = "%s:%d" % (os.path.basename(frames[-1].filename), frames[-1].lineno) if frames else "?"
    note(environ, op, "%s at %s: %s" % (exc.__class__.__name__, where, exc))


def attended(environ, hook_input):
    """Only the author's own conversation is journalled (FR-019, research.md R3)."""
    if hook_input.get("agent_id"):
        return False
    flag = environ.get("CLAUDE_CODE_SESSION_ATTENDED")
    entry = environ.get("CLAUDE_CODE_ENTRYPOINT")
    if flag is None and entry is None:
        return False
    if flag is not None and flag != "1":
        return False
    return entry is None or not entry.startswith("sdk-")


def claude_ancestor(protocol):
    """Pid of the nearest ancestor named `claude`, for Claude Code versions without CLAUDE_PID."""
    pid = os.getppid()
    for _ in range(ANCESTOR_DEPTH):
        if pid <= 1:
            return None
        proc = subprocess.run([protocol.PS, "-o", "ppid=,comm=", "-p", str(pid)], stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, env=protocol.PS_ENV, timeout=protocol.PS_TIMEOUT)
        fields = proc.stdout.decode("utf-8", "replace").split(None, 1)
        if len(fields) < 2:
            return None
        # comm is a bare name when started through PATH and the full path otherwise.
        if os.path.basename(fields[1].strip()) == "claude":
            return pid
        pid = int(fields[0])
    return None


def identity(environ, protocol):
    """(pid, start time) of the Claude Code process: the key of its session."""
    pid = None
    value = environ.get("CLAUDE_PID", "")
    if value.isdigit():
        pid = int(value)
    if pid is None:
        pid = claude_ancestor(protocol)
    if pid is None:
        raise HookError("no claude process among the ancestors and no CLAUDE_PID")
    start = protocol.proc_start(pid)
    if start is None:
        raise HookError("process %d is gone" % pid)
    return pid, start


def account(environ):
    """Label of the cswap profile: `cswap run` sets CLAUDE_CONFIG_DIR; cswap itself costs ~0.25 s a call."""
    value = environ.get("CLAUDE_CONFIG_DIR", "").rstrip("/")
    return os.path.basename(value) or None


def clipped(value, protocol):
    if isinstance(value, str):
        return protocol.clip_text(value)
    if isinstance(value, dict):
        return {key: clipped(item, protocol) for key, item in value.items()}
    return value


def observe_request(hook_input, environ, pid, start, version, protocol):
    text = next((hook_input[key] for key in TEXT_FIELDS if isinstance(hook_input.get(key), str)), None)
    detail = {key: hook_input[key] for key in DETAIL_FIELDS if isinstance(hook_input.get(key), str)}
    request = {
        "op": "observe",
        "v": version,
        "uid": uuid.uuid4().hex,  # the socket copy and the spool copy of one event share it
        "pid": pid,
        "proc_start": start,
        "session_id": hook_input.get("session_id"),
        "cwd": hook_input.get("cwd") or os.getcwd(),
        "at": protocol.utc_now(),
        "cc_version": hook_input.get("version"),
        "account": account(environ),
        "event": hook_input.get("hook_event_name"),
        "title": hook_input.get("session_title"),
        "text": text,
        "detail": detail,
    }
    return clipped(request, protocol)


def exchange(sock_path, request, reply_budget):
    """The mailbox's answer, or None when it is down or misses the budget."""
    line = (json.dumps(request, ensure_ascii=False) + "\n").encode("utf-8")
    conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        conn.settimeout(CONNECT_BUDGET)
        conn.connect(str(sock_path))
        deadline = time.monotonic() + reply_budget
        conn.settimeout(reply_budget)
        conn.sendall(line)
        received = b""
        while b"\n" not in received:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            conn.settimeout(remaining)
            chunk = conn.recv(65536)
            if not chunk:
                return None
            received += chunk
        answer = json.loads(received.split(b"\n", 1)[0].decode("utf-8", "replace"))
        return answer if isinstance(answer, dict) else None
    except (OSError, ValueError):  # socket.timeout is an OSError
        return None
    finally:
        conn.close()


def count_lines(path):
    try:
        with open(path, "rb") as handle:
            return sum(chunk.count(b"\n") for chunk in iter(lambda: handle.read(1 << 16), b""))
    except FileNotFoundError:
        return 0


def spool(layout, request, protocol):
    os.makedirs(str(layout.spool), mode=0o700, exist_ok=True)
    stem = os.path.join(str(layout.spool), protocol.spool_stem(request["pid"], request["proc_start"]))
    current, older = stem + ".jsonl", stem + ".1"
    try:
        full = os.path.getsize(current) >= protocol.SPOOL_ROTATE_BYTES
    except FileNotFoundError:
        full = False
    if full:
        # Two hooks of one session rotating at the same instant may count the same `.1` twice: the count is a
        # notice for Duet, and an overcount there costs less than a lock every hook would wait on.
        dropped = count_lines(older)
        try:
            os.replace(current, older)
        except FileNotFoundError:
            dropped = 0  # the other hook rotated first
        if dropped:
            protocol.add_lost(stem + ".lost", dropped)
    data = (json.dumps(request, ensure_ascii=False) + "\n").encode("utf-8")
    fd = os.open(current, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, data)  # one write with O_APPEND: lines of concurrent hooks never interleave
    finally:
        os.close(fd)


def run(op, environ, stdin):
    sys.path.insert(0, HERE)  # `python3 -I` leaves the script's own directory off sys.path
    from duet_mailbox import PROTOCOL_VERSION, config, protocol

    layout = config.paths()
    if not layout.home.is_dir() or not layout.config.is_file():
        return 0  # no mailbox installed here (a public clone): nothing to do
    if op not in ("observe",) + LATER:
        raise HookError("unknown subcommand %r" % op)
    hook_input = json.loads(stdin.read().decode("utf-8", "replace") or "{}")
    if not isinstance(hook_input, dict):
        raise HookError("hook input is not a JSON object")
    if not attended(environ, hook_input) or op in LATER:
        return 0
    pid, start = identity(environ, protocol)
    request = observe_request(hook_input, environ, pid, start, PROTOCOL_VERSION, protocol)
    answer = exchange(layout.sock, request, REPLY_BUDGET["observe"])
    if answer is None or answer.get("error") in SPOOL_ON:
        spool(layout, request, protocol)
    elif answer.get("error"):
        note(environ, op, "mailbox answered %s" % answer["error"])
    return 0


def main(argv, environ, stdin):
    op = argv[1] if len(argv) > 1 else ""
    try:
        return run(op, environ, stdin)
    except SystemExit:
        raise
    except BaseException as exc:  # noqa: BLE001 — the session must not see the hook fail (FR-012)
        note_failure(environ, op, exc)
        return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv, os.environ, sys.stdin.buffer))
