#!/usr/bin/env python3
"""Claude Code hook of the Duet mailbox: `python3 -I hook.py observe|deliver|wait` (contracts/settings-hooks.md).

It never fails the session (FR-012): every exception but SystemExit becomes a line of logs/hook.log and exit 0;
the one other exit is 2 from `wait`, which is a delivery. A mailbox that is down or late costs at most the budgets
of contracts/hook-socket.md, and the event goes to the spool instead (data-model.md §Spool). Python 3.9, stdlib
only (ADR-012).
"""
import json
import os
import select
import socket
import stat
import subprocess
import sys
import time
import traceback
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
OPS = ("observe", "deliver", "wait")
CONNECT_BUDGET = 0.3
REPLY_BUDGET = {"observe": 0.3, "deliver": 1.5}
ANCESTOR_DEPTH = 64
LOG_LIMIT = 64 * 1024
SESSION_FILE_LIMIT = 64 * 1024  # the file is ~700 bytes; the bound is for the hook that must never wait on a big one
# Which input field carries the text and the detail; the first present wins, whatever the event, so an event
# Claude Code adds later still arrives with its known fields (FR-022).
TEXT_FIELDS = ("prompt", "last_assistant_message", "message")
DETAIL_FIELDS = ("source", "reason", "notification_type")
# Answers after which the event goes to the spool. The mailbox drops a repeated uid, so spooling an event it
# may already hold costs nothing, while a lost one is gone. A waiter retries after them instead.
SPOOL_ON = ("write_failed", "internal")
# One origin frame for both paths into the session (FR-008, research.md R4).
FRAME = "Сообщение автора через Duet:"
WAIT_FIELDS = ("v", "pid", "proc_start", "session_id", "cwd", "at", "cc_version", "account")
# Below the `timeout: 86400` of the registration, so the waiter leaves on its own (contracts/hook-socket.md §wait).
WAIT_DEADLINE = 86000.0
RECONNECT_SECONDS = 10.0
LIVENESS_SECONDS = 30.0  # kqueue reports the end of the process at once; this poll only backs it up
EXITED = "exited"
EXPIRED = "expired"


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


def session_title(hook_input, environ, pid):
    """The input's `session_title`, else the name Claude Code keeps in `<config dir>/sessions/<pid>.json`.

    The input carries the field only for a session the author named (`--name`, `/rename`); a generated name
    reaches nobody but that file. The file is undocumented, so a read that fails is a null title and nothing
    else: an exception here would lose the whole event, and the hook is bound by FR-012 and its budgets.
    """
    given = hook_input.get("session_title")
    if isinstance(given, str) and given.strip():
        return given
    try:
        config_dir = environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
        # O_NONBLOCK: opening a FIFO for reading would wait for a writer, and no budget of the hook covers that.
        fd = os.open(os.path.join(config_dir, "sessions", "%d.json" % pid), os.O_RDONLY | os.O_NONBLOCK)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                return None
            name = json.loads(os.read(fd, SESSION_FILE_LIMIT).decode("utf-8", "replace")).get("name")
        finally:
            os.close(fd)
    except Exception:  # noqa: BLE001 — no file, a cut or foreign format, a recursion limit: all mean no title
        return None
    return name if isinstance(name, str) and name.strip() else None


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
        "title": session_title(hook_input, environ, pid),
        "text": text,
        "detail": detail,
    }
    return clipped(request, protocol)


def encoded(request):
    return (json.dumps(request, ensure_ascii=False) + "\n").encode("utf-8")


def parsed(received):
    answer = json.loads(received.split(b"\n", 1)[0].decode("utf-8", "replace"))
    return answer if isinstance(answer, dict) else None


def exchange(sock_path, request, reply_budget):
    """The mailbox's answer, or None when it is down or misses the budget."""
    conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        conn.settimeout(CONNECT_BUDGET)
        conn.connect(str(sock_path))
        deadline = time.monotonic() + reply_budget
        conn.settimeout(reply_budget)
        conn.sendall(encoded(request))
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
        return parsed(received)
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


def framed(answer):
    """The text a batch reaches the session with, or None when the answer carries no message."""
    messages = answer.get("messages")
    texts = [item["text"] for item in messages or () if isinstance(item, dict) and isinstance(item.get("text"), str)]
    return FRAME + "\n" + "\n\n".join(texts) if texts else None


def observe(layout, request, environ, protocol):
    answer = exchange(layout.sock, request, REPLY_BUDGET["observe"])
    if answer is None or answer.get("error") in SPOOL_ON:
        spool(layout, request, protocol)
    elif answer.get("error"):
        note(environ, "observe", "mailbox answered %s" % answer["error"])
    return 0


def deliver(layout, request, hook_input, environ, protocol, stdout):
    """Stop: hand the session its queue as a `block` reason; the mailbox also records the result from this call."""
    asked = dict(request, op="deliver", result_text=request["text"],
                 stop_hook_active=hook_input.get("stop_hook_active") is True)
    del asked["text"]
    answer = exchange(layout.sock, asked, REPLY_BUDGET["deliver"])
    if answer is None or answer.get("error") in SPOOL_ON:
        spool(layout, dict(request, event="Stop"), protocol)  # the spool knows one format: observe
        return 0
    if answer.get("error"):
        note(environ, "deliver", "mailbox answered %s" % answer["error"])
        return 0
    reason = framed(answer)
    if reason is not None:
        stdout.write(encoded({"decision": "block", "reason": reason}))
        stdout.flush()
    return 0


def wait_deadline(environ):
    try:
        return float(environ.get("DUET_HOOK_WAIT_DEADLINE", WAIT_DEADLINE))
    except ValueError:
        return WAIT_DEADLINE


class Watch:
    """One kqueue for the end of the session process and the mailbox connection, with a ps poll behind it."""

    def __init__(self, pid, start, protocol):
        self.pid, self.start, self.protocol = pid, start, protocol
        self.kq = select.kqueue()
        try:
            self.kq.control([select.kevent(pid, select.KQ_FILTER_PROC, select.KQ_EV_ADD | select.KQ_EV_ONESHOT,
                                           select.KQ_NOTE_EXIT)], 0, 0)
            self.ended = False
        except ProcessLookupError:
            self.ended = True

    def close(self):
        self.kq.close()

    def alive(self):
        try:
            return self.protocol.same_start(self.protocol.proc_start(self.pid), self.start)
        except self.protocol.ProcessCheckError:
            return True  # ps itself failed: says nothing about the session

    def pause(self, seconds, conn=None):
        """Wait up to `seconds` for `conn` to become readable; False once the session process has ended."""
        if conn is not None:
            self.kq.control([select.kevent(conn.fileno(), select.KQ_FILTER_READ, select.KQ_EV_ADD)], 0, 0)
        try:
            events = self.kq.control(None, 2, max(0.0, min(seconds, LIVENESS_SECONDS)))
        finally:
            if conn is not None:
                self.kq.control([select.kevent(conn.fileno(), select.KQ_FILTER_READ, select.KQ_EV_DELETE)], 0, 0)
        if any(event.filter == select.KQ_FILTER_PROC for event in events):
            self.ended = True
        elif not events and seconds > LIVENESS_SECONDS:
            self.ended = not self.alive()
        return not self.ended


def hold(sock_path, request, watch, deadline):
    """One `wait` connection: the answer, EXITED, EXPIRED, or None when the mailbox is down or hung up."""
    conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        conn.settimeout(CONNECT_BUDGET)
        conn.connect(str(sock_path))
        conn.sendall(encoded(request))
        conn.setblocking(False)
        received = b""
        while b"\n" not in received:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return EXPIRED
            if not watch.pause(remaining, conn):
                return EXITED
            try:
                chunk = conn.recv(65536)
            except BlockingIOError:
                continue  # woken by the timeout of a liveness check
            if not chunk:
                return None
            received += chunk
        return parsed(received)
    except (OSError, ValueError):
        return None
    finally:
        conn.close()


def wait(layout, request, pid, start, environ, protocol, stderr):
    """`asyncRewake` waiter: exit 2 with the batch on stderr wakes an idle session (research.md R1)."""
    asked = {key: request[key] for key in WAIT_FIELDS}
    asked["op"] = "wait"
    deadline = time.monotonic() + wait_deadline(environ)
    watch = Watch(pid, start, protocol)
    try:
        while not watch.ended:
            answer = hold(layout.sock, asked, watch, deadline)
            if answer in (EXITED, EXPIRED):
                return 0
            if answer is None or answer.get("error") in SPOOL_ON:
                # Down or restarting, the sleep of the Mac included: the waiter outlives it while the session does.
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return 0
                pause_until = time.monotonic() + min(RECONNECT_SECONDS, remaining)
                while watch.pause(pause_until - time.monotonic()) and time.monotonic() < pause_until:
                    pass
                continue
            reason = framed(answer)
            if reason is not None:
                stderr.write((reason + "\n").encode("utf-8"))
                stderr.flush()
                return 2
            if not (answer.get("superseded") or answer.get("cancel")):
                note(environ, "wait", "mailbox answered %s" % (answer.get("error") or "an unknown form"))
            return 0
        return 0
    finally:
        watch.close()


def run(op, environ, stdin, stdout, stderr):
    sys.path.insert(0, HERE)  # `python3 -I` leaves the script's own directory off sys.path
    from duet_mailbox import PROTOCOL_VERSION, config, protocol

    layout = config.paths()
    if not layout.home.is_dir() or not layout.config.is_file():
        return 0  # no mailbox installed here (a public clone): nothing to do
    if op not in OPS:
        raise HookError("unknown subcommand %r" % op)
    hook_input = json.loads(stdin.read().decode("utf-8", "replace") or "{}")
    if not isinstance(hook_input, dict):
        raise HookError("hook input is not a JSON object")
    if not attended(environ, hook_input):
        return 0
    pid, start = identity(environ, protocol)
    request = observe_request(hook_input, environ, pid, start, PROTOCOL_VERSION, protocol)
    if op == "deliver":
        return deliver(layout, request, hook_input, environ, protocol, stdout)
    if op == "wait":
        return wait(layout, request, pid, start, environ, protocol, stderr)
    return observe(layout, request, environ, protocol)


def main(argv, environ, stdin, stdout, stderr):
    op = argv[1] if len(argv) > 1 else ""
    try:
        return run(op, environ, stdin, stdout, stderr)
    except SystemExit:
        raise
    except BaseException as exc:  # noqa: BLE001 — the session must not see the hook fail (FR-012)
        note_failure(environ, op, exc)
        return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv, os.environ, sys.stdin.buffer, sys.stdout.buffer, sys.stderr.buffer))
