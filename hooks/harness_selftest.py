#!/usr/bin/env python3
"""SessionStart hook: write one `harness self-test` line into context; the why is CLAUDE.md §Harness self-test.

Every outcome, a crash of the checks included, ends in that line: a missing line must keep meaning
"settings.json never ran this hook", not "the hook fell over". Never blocks — SessionStart cannot
stop a session. Runs on the system python 3.9. Test overrides: HARNESS_CLAUDE_DIR, HARNESS_SETTINGS.
"""
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time

CLAUDE_DIR = os.environ.get("HARNESS_CLAUDE_DIR") or os.path.expanduser("~/.claude")
SETTINGS = os.environ.get("HARNESS_SETTINGS") or os.path.join(CLAUDE_DIR, "settings.json")
# Not checked against Claude Code: an unknown level is reported, never failed on.
EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")
PROBE_COMMAND = "rm -rf ~"
RUNNER_SILENCE = 3600  # four missed passes of the deferred runner
LEAK_HOOKS = ("pre-commit", "pre-merge-commit", "commit-msg", "pre-push")
# The links into private/, one per explicit .gitignore line (a new link needs both); a public clone has none.
PRIVATE_LINKS = ("rules/private.md", "skills/asana", "mcp/gsheets", "docs/specs/gsc-oauth-app.md")


def script_of(command):
    """The local script a hook command runs, or None when it names none this check can resolve."""
    try:
        tokens = shlex.split(command)
    except ValueError:
        return None
    for token in tokens:
        path = os.path.expandvars(os.path.expanduser(token))
        if path.endswith((".sh", ".py")) and "/" in path:
            # A variable the hook process sets but this one lacks ($CLAUDE_PROJECT_DIR) is unknown, not missing.
            return None if "$" in path else path
    return None


def registered(settings):
    """(event, matcher, command) for every hook command in settings."""
    hooks = settings.get("hooks") or {}
    if not isinstance(hooks, dict):
        raise ValueError("`hooks` is not an object")
    out = []
    for event, groups in hooks.items():
        for group in groups or []:
            for hook in group.get("hooks") or []:
                if hook.get("type") == "command" and hook.get("command"):
                    out.append((event, group.get("matcher") or "", hook["command"]))
    return out


def probe_guard(path):
    """None when the guard denies the probe, else what it did instead."""
    payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": PROBE_COMMAND}})
    try:
        proc = subprocess.run(
            [path], input=payload, capture_output=True, text=True, errors="replace", timeout=10
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return "не запустился: %s" % exc.__class__.__name__
    if proc.returncode != 0:
        return "вышел с кодом %d вместо deny" % proc.returncode
    try:
        decision = json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"]
    except (ValueError, KeyError, TypeError):
        return "пропустил `%s` (нет deny JSON на stdout)" % PROBE_COMMAND
    if decision != "deny":
        return "вернул `%s` вместо deny" % decision
    return None


def probe_usage_line(command):
    """None when the usage hook runs clean on a session with no snapshot, else what it did instead.

    usage_line.py swallows every failure so the author's message goes through; its error log is
    the only trace, so a growing log is the failure signal, not the exit code alone.
    """
    log = os.path.join(os.environ.get("USAGE_DIR") or os.path.join(CLAUDE_DIR, "usage"), "hook-errors.log")

    def size():
        try:
            return os.path.getsize(log)
        except OSError:
            return 0

    before = size()
    argv = [os.path.expandvars(os.path.expanduser(t)) for t in shlex.split(command)]
    payload = json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": "harness-selftest-probe", "prompt": ""})
    try:
        proc = subprocess.run(argv, input=payload, capture_output=True, text=True, errors="replace", timeout=10)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return "не запустился: %s" % exc.__class__.__name__
    if proc.returncode != 0:
        return "вышел с кодом %d" % proc.returncode
    if proc.stdout.strip():
        return "напечатал вывод для сессии без снимка"
    if size() != before:
        try:
            with open(log, encoding="utf-8", errors="replace") as fh:
                last = fh.read().strip().splitlines()[-1]
        except (OSError, IndexError):
            last = "?"
        return "записал сбой: %s" % last
    return None


def git_out(*args):
    """stdout of `git -C CLAUDE_DIR <args>`, or None when git fails or is missing."""
    try:
        proc = subprocess.run(
            ["git", "-C", CLAUDE_DIR] + list(args), capture_output=True, text=True, errors="replace", timeout=10
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return proc.stdout.strip() if proc.returncode == 0 else None


def repository_checks(failures, facts):
    """Leak hooks wired and the private part resolving; only where CLAUDE_DIR is itself a git repository."""
    top = git_out("rev-parse", "--show-toplevel")
    if top is None or os.path.realpath(top) != os.path.realpath(CLAUDE_DIR):
        return
    wanted = os.path.join(CLAUDE_DIR, "githooks")
    value = git_out("config", "core.hooksPath") or ""
    # Git resolves a relative core.hooksPath against the work tree's top.
    if not value or os.path.realpath(os.path.join(CLAUDE_DIR, os.path.expanduser(value))) != os.path.realpath(wanted):
        failures.append("core.hooksPath не githooks (`%s`)" % (value or "не задан"))
    else:
        idle = ["githooks/" + h for h in LEAK_HOOKS if not os.access(os.path.join(wanted, h), os.X_OK)]
        if idle:
            failures.append("core.hooksPath не githooks: не исполняемые %s" % ", ".join(idle))
        else:
            facts.append("leak hooks wired")
    for rel in PRIVATE_LINKS:
        path = os.path.join(CLAUDE_DIR, rel)
        if os.path.islink(path) and not os.path.exists(path):
            failures.append("битая ссылка приватной части: %s" % rel)
    # leakscan skips the denylist check with exit 0 when the file is gone, so only this line shows the loss.
    private = os.path.join(CLAUDE_DIR, "private")
    if os.path.isdir(private) or any(os.path.lexists(os.path.join(CLAUDE_DIR, rel)) for rel in PRIVATE_LINKS):
        if not os.path.isfile(os.path.join(private, "denylist.tsv")):
            failures.append("нет private/denylist.tsv: commit проходят без проверки списка запрещённых строк")
    if shutil.which("gitleaks") is None:
        failures.append("gitleaks не найден в PATH: pre-commit, pre-merge-commit и commit-msg откажут (brew install gitleaks)")


def awake_seconds():
    """Seconds since the Mac last woke or booted; None when sysctl does not say."""
    if os.environ.get("HARNESS_AWAKE_SECONDS"):
        return float(os.environ["HARNESS_AWAKE_SECONDS"])
    try:
        proc = subprocess.run(
            ["/usr/sbin/sysctl", "-n", "kern.waketime", "kern.boottime"], capture_output=True, text=True, timeout=5
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    since = [int(s) for s in re.findall(r"\bsec = (\d+)", proc.stdout)]
    return time.time() - max(since) if since else None


def deferred_runner_check(failures, facts):
    """The runner of skills/later reports every trouble but its own silence. No LaunchAgent: not installed."""
    agent = os.environ.get("HARNESS_RUNNER_PLIST") or os.path.expanduser("~/Library/LaunchAgents/local.claude.deferred.plist")
    if not os.path.exists(agent):
        return
    hint = ": `python3 ~/.claude/skills/later/scripts/later.py status`"
    beat = os.path.join(CLAUDE_DIR, "deferred", "heartbeat")
    undelivered = 0
    try:
        silent = time.time() - os.path.getmtime(beat)
        with open(beat, encoding="utf-8") as fh:
            undelivered = int(json.load(fh)["undelivered"])
    except FileNotFoundError:
        silent = time.time() - os.path.getmtime(agent)  # installed and no pass has gone well yet
    except (OSError, ValueError, KeyError, TypeError) as exc:
        failures.append("отметка журнала отложенных задач не читается (%s)%s" % (exc.__class__.__name__, hint))
        return
    awake = awake_seconds()
    if undelivered:
        failures.append("журнал отложенных задач сутки не может отправить сообщений: %d%s" % (undelivered, hint))
    if silent <= RUNNER_SILENCE:
        facts.append("deferred runner alive")
    elif awake is not None and awake <= RUNNER_SILENCE:
        facts.append("deferred runner silent for %d min, the Mac woke recently" % (silent // 60))
    else:
        failures.append("журнал отложенных задач молчит %d мин%s" % (silent // 60, hint))


def run_checks(hook_input):
    failures = []
    facts = []
    deferred_runner_check(failures, facts)

    try:
        with open(SETTINGS, encoding="utf-8") as fh:
            settings = json.load(fh)
    except (OSError, ValueError) as exc:
        failures.append("settings.json не читается (%s)" % exc.__class__.__name__)
        return failures, facts
    if not isinstance(settings, dict):
        failures.append("settings.json — не JSON object")
        return failures, facts

    hooks = registered(settings)
    scripts = sorted({s for s in (script_of(c) for _, _, c in hooks) if s})
    for path in scripts:
        if not os.path.isfile(path):
            failures.append("нет файла hook: %s" % path)
        elif path.endswith(".sh") and not os.access(path, os.X_OK):
            failures.append("hook не исполняемый: %s" % path)
    facts.append("%d hook scripts" % len(scripts))

    # A broken status line script blanks the status line, and with it the usage snapshot hooks/usage.py reads.
    status_line = settings.get("statusLine")
    command = status_line.get("command") if isinstance(status_line, dict) else None
    status_script = script_of(command) if isinstance(command, str) else None
    if status_script:
        if not os.path.isfile(status_script):
            failures.append("нет скрипта строки состояния: %s" % status_script)
        elif not os.access(status_script, os.X_OK):
            failures.append("строка состояния не исполняемая: %s" % status_script)
        else:
            facts.append("status line script present")

    for event, _, command in hooks:
        if event == "UserPromptSubmit" and (script_of(command) or "").endswith("/usage_line.py"):
            if os.path.isfile(script_of(command)):
                problem = probe_usage_line(command)
                if problem:
                    failures.append("usage_line.py %s" % problem)
                else:
                    facts.append("usage hook runs clean")

    if shutil.which("jq") is None:
        failures.append("jq не найден в PATH: shell hooks не выдают deny JSON")

    repository_checks(failures, facts)

    guards = [
        script_of(c)
        for event, matcher, c in hooks
        if event == "PreToolUse" and "Bash" in matcher and (script_of(c) or "").endswith("/guard.sh")
    ]
    if not guards:
        failures.append("guard.sh не зарегистрирован на PreToolUse(Bash)")
    elif os.path.isfile(guards[0]):
        problem = probe_guard(guards[0])
        if problem:
            failures.append("guard.sh %s" % problem)
        else:
            facts.append("guard denies `%s`" % PROBE_COMMAND)

    effort = settings.get("effortLevel")
    if effort is None:
        facts.append("effortLevel not set (default)")
    elif effort not in EFFORT_LEVELS:
        facts.append("effortLevel `%s` is not a level this check knows (%s)" % (effort, "/".join(EFFORT_LEVELS)))
    else:
        facts.append("effortLevel %s configured (the effective level is invisible to hooks)" % effort)

    model = hook_input.get("model")
    if isinstance(model, dict):
        model = model.get("id") or model.get("display_name")
    facts.append("model %s" % (model or "unknown"))
    return failures, facts


def main():
    try:
        hook_input = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        hook_input = {}
    if not isinstance(hook_input, dict):
        hook_input = {}

    try:
        failures, facts = run_checks(hook_input)
    except Exception as exc:  # noqa: BLE001 — any crash must still become the line
        failures, facts = ["self-test упал: %s: %s" % (exc.__class__.__name__, exc)], []
    if failures:
        detail = "; ".join(failures)
        context = (
            "harness self-test FAILED: %s. Say so in the first line of your next reply, before any "
            "work, and do not count on the hooks named here." % detail
        )
        out = {
            "systemMessage": "harness self-test FAILED: %s" % detail,
            "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context},
        }
    else:
        out = {
            "hookSpecificOutput": {
                "hookEventName": "SessionStart",
                "additionalContext": "harness self-test ok: %s." % ", ".join(facts),
            }
        }
    sys.stdout.write(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
