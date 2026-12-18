#!/usr/bin/env python3
"""Context fill of a session and the cswap account pool against hooks/usage-thresholds.json.

CLI contract and output shapes: docs/specs/usage-thresholds.md. Runs on the
system python 3.9 (ADR-012). Overrides, read by tests: USAGE_DIR, USAGE_CSWAP_BIN, USAGE_THRESHOLDS,
USAGE_SETTINGS; statusline-command.sh adds USAGE_STATUSLINE_INNER.
"""
import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

HOOKS_DIR = os.path.dirname(os.path.abspath(__file__))
CLAUDE_DIR = os.path.dirname(HOOKS_DIR)
DEFAULTS = {"context": {"warn": 60.0, "close_step": 75.0}, "quota": {"warn": 95.0}, "freshness_seconds": 600.0}
# Matched with fullmatch: `$` would let a trailing newline into a file name the bash wrapper rejects.
SESSION_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
CSWAP_SCHEMA = 1
QUOTA_TIMEOUT = 10.0
# The UserPromptSubmit hook has 0.95 s in all; one `cswap list` takes ~0.25 s, start-up on 3.9 up to ~0.2 s.
HOOK_CSWAP_TIMEOUT = 0.6
CLOSE_STEP_TEXT = "close-step: finish the current edit, offer /commit, do not start the next step until the author answers"


def usage_dir():
    return os.environ.get("USAGE_DIR") or os.path.join(CLAUDE_DIR, "usage")


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def parse_time(value):
    """Epoch seconds of an ISO-8601 string or an epoch number; None when it is neither."""
    if is_number(value):
        return float(value)
    if not isinstance(value, str) or not value:
        return None
    text = value.strip().replace("Z", "+00:00")
    # 3.9's fromisoformat takes only 3 or 6 fraction digits.
    text = re.sub(r"(\.\d+)", lambda m: (m.group(1) + "000000")[:7], text, count=1)
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.timestamp()


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_thresholds():
    """(thresholds, reason); reason names why DEFAULTS apply instead of the file."""
    path = os.environ.get("USAGE_THRESHOLDS") or os.path.join(HOOKS_DIR, "usage-thresholds.json")
    try:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
    except FileNotFoundError:
        return DEFAULTS, "no %s" % os.path.basename(path)
    except (OSError, ValueError) as exc:
        return DEFAULTS, "%s unreadable (%s)" % (os.path.basename(path), exc.__class__.__name__)
    try:
        out = {
            "context": {"warn": raw["context"]["warn"], "close_step": raw["context"]["close_step"]},
            "quota": {"warn": raw["quota"]["warn"]},
            "freshness_seconds": raw["freshness_seconds"],
        }
    except (KeyError, TypeError):
        return DEFAULTS, "%s lacks a key" % os.path.basename(path)
    values = [out["context"]["warn"], out["context"]["close_step"], out["quota"]["warn"], out["freshness_seconds"]]
    if not all(is_number(v) and v > 0 for v in values):
        return DEFAULTS, "%s holds a value that is not a positive number" % os.path.basename(path)
    return out, None


# --- cswap ---------------------------------------------------------------------------------------


def cswap_binary():
    name = os.environ.get("USAGE_CSWAP_BIN") or "cswap"
    found = shutil.which(name)
    if found is None and name == "cswap":
        # A hook process may lack ~/.local/bin, where `uv tool` puts cswap.
        candidate = os.path.expanduser("~/.local/bin/cswap")
        found = candidate if os.access(candidate, os.X_OK) else None
    return found


def cswap_read(calls, timeout):
    """Run cswap with each argument list in parallel; [(json or None, why or None)] in the same order."""
    binary = cswap_binary()
    if binary is None:
        return [(None, "cswap not found")] * len(calls)
    deadline = time.monotonic() + timeout
    procs = []
    try:
        for args in calls:
            try:
                procs.append(
                    subprocess.Popen(
                        [binary] + args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
                    )
                )
            except OSError as exc:
                procs.append(exc)
        results = []
        for proc in procs:
            if isinstance(proc, OSError):
                results.append((None, "cswap did not start (%s)" % proc.__class__.__name__))
                continue
            try:
                out, _ = proc.communicate(timeout=max(0.01, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                results.append((None, "cswap timed out after %.1f s" % timeout))
                continue
            if proc.returncode != 0:
                results.append((None, "cswap exited %d" % proc.returncode))
                continue
            try:
                results.append((json.loads(out.decode("utf-8", "replace")), None))
            except ValueError:
                results.append((None, "cswap printed no JSON"))
        return results
    finally:
        for proc in procs:
            if not isinstance(proc, OSError) and proc.poll() is None:
                proc.kill()
                proc.wait()


def cswap_config(config_json):
    """(threshold, weekly_threshold or None, why); why is set when the switch line cannot be read."""
    if not isinstance(config_json, dict) or not isinstance(config_json.get("settings"), list):
        return None, None, "cswap config list carries no settings"
    values = {}
    for row in config_json["settings"]:
        if isinstance(row, dict) and isinstance(row.get("key"), str):
            values[row["key"]] = row.get("value")
    threshold = values.get("autoswitch.threshold")
    weekly = values.get("autoswitch.weeklyThreshold")
    if not is_number(threshold):
        return None, None, "cswap autoswitch.threshold is not a number"
    if weekly is not None and not is_number(weekly):
        return None, None, "cswap autoswitch.weeklyThreshold is not a number"
    return float(threshold), (float(weekly) if weekly is not None else None), None


def window_of(raw):
    """(pct, resets_at epoch or None) of one cswap usage window; None when it is not a window."""
    if not isinstance(raw, dict) or not is_number(raw.get("pct")) or raw["pct"] < 0:
        return None
    resets = raw.get("resetsAt")
    resets_at = parse_time(resets) if resets is not None else None
    if resets is not None and resets_at is None:
        return None
    return float(raw["pct"]), resets_at


def account_windows(row, now):
    """(five_hour, seven_day, scoped list of (name, window), age_seconds, why); why set when the row has no numbers.

    A window past its resetsAt is returned as None: its number no longer describes the account (FR-005).
    """
    status = row.get("usageStatus")
    usage = row.get("usage")
    if status != "ok" or not isinstance(usage, dict):
        return None, None, [], None, "usageStatus %s" % status
    age = row.get("usageAgeSeconds")
    if not is_number(age):
        return None, None, [], None, "no usageAgeSeconds"

    def fresh(window):
        if window is None or (window[1] is not None and window[1] <= now):
            return None
        return window

    scoped = []
    raw_scoped = usage.get("scoped", [])
    if isinstance(raw_scoped, list):
        for raw in raw_scoped:
            if isinstance(raw, dict) and isinstance(raw.get("name"), str) and raw["name"]:
                scoped.append((raw["name"], fresh(window_of(raw))))
    return fresh(window_of(usage.get("fiveHour"))), fresh(window_of(usage.get("sevenDay"))), scoped, float(age), None


def evaluate_account(row, line_config, model, now, freshness):
    """One account of the pool: numbers, its switch lines and `exhausted` true/false/null (null = unknown).

    An over-line window stays exhausted until its resetsAt however old the observation: cswap polls an
    exhausted account only every 600 s ±10%, and a stale headroom reading would not block a dispatch
    anyway.
    """
    out = {"number": row.get("number"), "active": row.get("active") is True, "disabled": row.get("disabled") is True}
    five, seven, scoped, age, why = account_windows(row, now)
    out["five_hour"] = five[0] if five else None
    out["seven_day"] = seven[0] if seven else None
    out["scoped"] = [{"name": name, "pct": w[0] if w else None} for name, w in scoped]
    out["age_seconds"] = int(age) if age is not None else None

    threshold, weekly, config_why = line_config
    override = row.get("threshold")
    if override is not None and not is_number(override):
        config_why = "cswap threshold of this account is not a number"
    if config_why:
        out.update(switch_threshold=None, weekly_threshold=None, exhausted=None, why=config_why)
        return out
    switch = float(override) if override is not None else threshold
    weekly_line = weekly if weekly is not None else switch
    out["switch_threshold"] = switch
    out["weekly_threshold"] = weekly_line
    if why:
        out.update(exhausted=None, why=why)
        return out

    relevant = [("5h", five, switch), ("7d", seven, weekly_line)]
    if model:
        relevant += [(name, w, weekly_line) for name, w in scoped if name.lower() in model.lower()]
    stale = age > freshness
    over, missing = [], []
    for label, window, line in relevant:
        if window is None:
            missing.append(label)
        elif window[0] >= line and not (stale and window[1] is None):
            over.append(window[1])
        elif stale or window[0] >= line:
            missing.append(label)
    if over:
        # The account is back only when every window over its line has reset.
        out["exhausted"] = True
        out["frees_at"] = iso(max(over)) if all(r is not None for r in over) else None
    elif stale:
        out.update(exhausted=None, why="observed %d s ago" % age)
    elif missing:
        out.update(exhausted=None, why="no current %s window" % "/".join(missing))
    else:
        out["exhausted"] = False
    return out


def pool_decision(list_json, list_why, config_json, config_why, model, thresholds, now=None):
    """Stop only when every rotation account is known and exhausted; anything unknown never stops."""
    now = time.time() if now is None else now
    result = {"stop": False, "unknown": True, "accounts": [], "nearest_reset": None}
    if list_json is None:
        result["why"] = list_why
        return result
    if not isinstance(list_json, dict) or list_json.get("schemaVersion") != CSWAP_SCHEMA:
        result["why"] = "cswap list schemaVersion is not %d: the disabled flag cannot be read" % CSWAP_SCHEMA
        return result
    rows = list_json.get("accounts")
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        result["why"] = "cswap list carries no account rows"
        return result
    # isinstance, not `in (True, False)`: 1 == True would pass a numeric flag as "in rotation".
    if any(r.get("disabled") is not None and not isinstance(r["disabled"], bool) for r in rows):
        result["why"] = "a disabled flag is not a bool: rotation membership is unknown"
        return result

    if config_json is None:
        line_config = (None, None, config_why)
    else:
        line_config = cswap_config(config_json)
    accounts = [evaluate_account(r, line_config, model, now, thresholds["freshness_seconds"]) for r in rows]
    result["accounts"] = accounts
    frees = [a["frees_at"] for a in accounts if not a["disabled"] and a["exhausted"] and a.get("frees_at")]
    result["nearest_reset"] = min(frees) if frees else None

    rotation = [a for a in accounts if not a["disabled"]]
    if not rotation:
        result["why"] = "no account in the cswap rotation"
    elif any(a["exhausted"] is False for a in rotation):
        result["unknown"] = False
    elif all(a["exhausted"] is True for a in rotation):
        result.update(stop=True, unknown=False)
    else:
        result["why"] = "; ".join("account %s: %s" % (a["number"], a["why"]) for a in rotation if a["exhausted"] is None)
    return result


def quota(model, timeout=QUOTA_TIMEOUT):
    thresholds, _ = load_thresholds()
    (list_json, list_why), (config_json, config_why) = cswap_read([["list", "--json"], ["config", "list", "--json"]], timeout)
    return pool_decision(list_json, list_why, config_json, config_why, model, thresholds)


def pct_text(value):
    return "?" if value is None else "%.0f%%" % value


def quota_text(answer):
    if answer.get("unknown") and not answer["accounts"]:
        return "pool: unknown (%s)" % answer.get("why")
    lines = []
    for a in answer["accounts"]:
        state = {True: "exhausted", False: "headroom", None: "unknown"}[a["exhausted"]]
        scoped = "".join(" · %s %s" % (s["name"], pct_text(s["pct"])) for s in a["scoped"])
        lines.append(
            "account %s%s%s: 5h %s · 7d %s%s — %s%s"
            % (
                a["number"],
                " (active)" if a["active"] else "",
                " (disabled)" if a["disabled"] else "",
                pct_text(a["five_hour"]),
                pct_text(a["seven_day"]),
                scoped,
                state,
                " (%s)" % a["why"] if a.get("why") else "",
            )
        )
    verdict = "stop" if answer["stop"] else ("unknown" if answer["unknown"] else "ok")
    tail = "" if not answer.get("nearest_reset") else ", nearest reset %s" % answer["nearest_reset"]
    if answer["unknown"] and answer.get("why"):
        tail += " (%s)" % answer["why"]
    lines.append("pool: %s%s" % (verdict, tail))
    return "\n".join(lines)


# --- session snapshot ----------------------------------------------------------------------------


def read_snapshot(session, freshness, now=None):
    """(snapshot, age_seconds) or (None, why)."""
    now = time.time() if now is None else now
    path = os.path.join(usage_dir(), "sessions", session + ".json")
    try:
        with open(path, encoding="utf-8") as fh:
            snap = json.load(fh)
    except FileNotFoundError:
        return None, "no status line snapshot for this session yet"
    except (OSError, ValueError) as exc:
        return None, "snapshot unreadable (%s)" % exc.__class__.__name__
    if not isinstance(snap, dict):
        return None, "snapshot is not an object"
    observed = parse_time(snap.get("observed_at"))
    if observed is None:
        return None, "snapshot has no observed_at"
    age = max(0.0, now - observed)
    if age > freshness:
        return None, "snapshot is %d s old" % age
    return snap, age


def pct_window(tokens, window, used):
    """The window `used` is a share of: the model's, or the smaller auto-compact window.

    Claude Code counts used_percentage against the auto-compact window, not context_window_size, and
    the payload carries no field naming that window (measured 2026-12-05 on 2.1.337, contrary to the
    status line docs), so it is recovered from the pair. The percent arrives whole, so the window it
    implies is an interval; the model's window inside it means the percent is of the model's window.
    """
    if used is None or window is None or tokens <= 0 or used <= 0:
        return window
    if window <= tokens * 100.0 / max(used - 0.5, 0.01):
        return window
    return int(round(tokens * 100.0 / used))


def context_of(snap, age):
    ctx = snap.get("context") if isinstance(snap.get("context"), dict) else {}
    tokens, window, used = ctx.get("tokens"), ctx.get("window"), ctx.get("used_pct")
    if not is_number(tokens):
        return {"known": False, "why": "the snapshot carries no context fill"}
    window = window if is_number(window) and window > 0 else None
    if window is None:
        used = None
    elif not is_number(used):
        used = tokens * 100.0 / window
    return {
        "known": True,
        "tokens": int(tokens),
        "window": int(window) if window is not None else None,
        "used_pct": round(float(used), 1) if used is not None else None,
        "pct_window": pct_window(tokens, int(window), used) if window is not None else None,
        "age_seconds": int(age),
    }


def context_text(ctx):
    """'76% (760k/1000k)', or the auto-compact window named when the percent is of it."""
    if ctx["pct_window"] == ctx["window"]:
        return "%s (%dk/%dk)" % (pct_text(ctx["used_pct"]), round(ctx["tokens"] / 1000.0), round(ctx["window"] / 1000.0))
    return "%s of the ~%dk auto-compact window (%dk tokens; model window %dk)" % (
        pct_text(ctx["used_pct"]),
        round(ctx["pct_window"] / 1000.0),
        round(ctx["tokens"] / 1000.0),
        round(ctx["window"] / 1000.0),
    )


def context(session):
    thresholds, _ = load_thresholds()
    snap, age = read_snapshot(session, thresholds["freshness_seconds"])
    if snap is None:
        return {"known": False, "why": age}
    return context_of(snap, age)


def configured_effort(model):
    """effortLevel from settings.json, a modelSettings entry for this model taking precedence; None when unset."""
    path = os.environ.get("USAGE_SETTINGS") or os.path.join(CLAUDE_DIR, "settings.json")
    try:
        with open(path, encoding="utf-8") as fh:
            settings = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(settings, dict):
        return None
    per_model = settings.get("modelSettings")
    if isinstance(per_model, dict) and isinstance(model, str):
        for key in (model, re.sub(r"\[.*\]$", "", model)):
            entry = per_model.get(key)
            if isinstance(entry, dict) and isinstance(entry.get("effortLevel"), str):
                return entry["effortLevel"]
    effort = settings.get("effortLevel")
    return effort if isinstance(effort, str) else None


def state_path(session):
    return os.path.join(usage_dir(), "delivered", session + ".json")


def load_state(session):
    try:
        with open(state_path(session), encoding="utf-8") as fh:
            state = json.load(fh)
    except (OSError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def save_state(session, state):
    """Atomic replace; a failure only costs a repeated line, never the author's message."""
    path = state_path(session)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".%s." % session, dir=os.path.dirname(path))
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(state, fh)
        os.replace(tmp, path)
    except OSError:
        pass


def cross(state, key, value, line, crossed):
    """Delivered-threshold transition of data-model.md; unknown values leave the mark alone."""
    if value is None:
        return
    if value >= line:
        if not state.get(key):
            crossed.append(key)
        state[key] = True
    else:
        state[key] = False


def active_quota(now, freshness):
    """(account number, 5h pct, 7d pct, why) of the account cswap marks active."""
    ((list_json, why),) = cswap_read([["list", "--json"]], HOOK_CSWAP_TIMEOUT)
    if list_json is None:
        return None, None, None, why
    if not isinstance(list_json, dict) or list_json.get("schemaVersion") != CSWAP_SCHEMA:
        return None, None, None, "cswap list schemaVersion is not %d" % CSWAP_SCHEMA
    rows = [r for r in list_json.get("accounts") or [] if isinstance(r, dict) and r.get("active") is True]
    if not rows:
        return None, None, None, "no active account in cswap"
    five, seven, _, age, why = account_windows(rows[0], now)
    if why is None and age > freshness:
        why = "observed %d s ago" % age
    return rows[0].get("number"), five[0] if five else None, seven[0] if seven else None, why


def snapshot_pct(rate_limits, key):
    window = rate_limits.get(key)
    pct = window.get("pct") if isinstance(window, dict) else None
    return float(pct) if is_number(pct) else None


def quota_needed(rate_limits, state, warn, line_goes_out):
    """Whether this prompt reads cswap (~0.25 s of the 1 s budget): the line goes out anyway, the
    snapshot's own account is at the warn line, or a quota mark is set and may have to drop."""
    if line_goes_out or state.get("quota.5h.warn") or state.get("quota.7d.warn"):
        return True
    return any(p is not None and p >= warn for p in (snapshot_pct(rate_limits, "five_hour"), snapshot_pct(rate_limits, "seven_day")))


def detect(snap, age, state, thresholds, now):
    """Apply the delivered-threshold transitions to `state`: (context, crossed keys, cswap reading or
    None, effort, configured effort when it differs)."""
    ctx = context_of(snap, age)
    crossed = []
    if ctx["known"] and ctx["used_pct"] is not None:
        cross(state, "context.warn", ctx["used_pct"], thresholds["context"]["warn"], crossed)
        cross(state, "context.close_step", ctx["used_pct"], thresholds["context"]["close_step"], crossed)

    effort = snap.get("effort") if isinstance(snap.get("effort"), str) else None
    differs = None
    if effort and not state.get("effort_checked"):
        state["effort_checked"] = True
        configured = configured_effort(snap.get("model"))
        differs = configured if configured and configured != effort else None

    reading = None
    rate_limits = snap.get("rate_limits")
    warn = thresholds["quota"]["warn"]
    # A session without rate_limits runs without subscription quotas: nothing to read from cswap.
    if isinstance(rate_limits, dict) and rate_limits and quota_needed(rate_limits, state, warn, bool(crossed) or bool(differs)):
        reading = active_quota(now, thresholds["freshness_seconds"])
        number, five, seven, why = reading
        if number is not None and not why:
            cross(state, "quota.5h.warn", five, warn, crossed)
            cross(state, "quota.7d.warn", seven, warn, crossed)
    return ctx, crossed, reading, effort, differs


def line(session, now=None):
    """(UserPromptSubmit output or None, commit); commit() saves the delivered-threshold state.

    The caller commits only once the output is out: a mark saved for a line that never reached the
    session would hold that line back until the value drops below its threshold again.
    """
    now = time.time() if now is None else now
    thresholds, thresholds_why = load_thresholds()
    snap, age = read_snapshot(session, thresholds["freshness_seconds"], now)
    if snap is None:
        return None, lambda: None
    state = load_state(session)
    before = dict(state)
    ctx, crossed, reading, effort, differs = detect(snap, age, state, thresholds, now)

    def commit():
        if state != before:
            save_state(session, state)

    return render(ctx, crossed, reading, effort, differs, thresholds, thresholds_why), commit


def render(ctx, crossed, reading, effort, differs, thresholds, thresholds_why):
    """The hook JSON for what detect() found, or None when nothing crossed and effort matches."""
    if not crossed and differs is None:
        return None

    if not ctx["known"]:
        ctx_part = "context unknown"
    elif ctx["used_pct"] is None:
        ctx_part = "context %dk tokens (window unknown)" % round(ctx["tokens"] / 1000.0)
    else:
        ctx_part = "context " + context_text(ctx)
        if "context.close_step" in crossed:
            ctx_part += " — " + CLOSE_STEP_TEXT
        elif "context.warn" in crossed:
            ctx_part += " — warn %s" % pct_text(thresholds["context"]["warn"])
    parts = [ctx_part]

    if reading is not None:
        number, five, seven, why = reading
        if number is None or why:
            parts.append("quota unknown (%s)" % why)
        else:
            warn = thresholds["quota"]["warn"]
            for key, label, value in (("quota.5h.warn", "5h", five), ("quota.7d.warn", "7d", seven)):
                text = "%s %s" % (label, pct_text(value))
                if key in crossed:
                    text += " — warn %s" % pct_text(warn)
                parts.append(text)
            parts.append("account %s" % number)

    if differs:
        parts.append("effort %s, settings.json sets %s" % (effort, differs))
    else:
        parts.append("effort %s" % (effort or "unknown"))
    if thresholds_why:
        parts.append("thresholds: defaults (%s)" % thresholds_why)
    out = {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": "usage: " + " · ".join(parts)}}
    if differs:
        out["systemMessage"] = "usage: сессия идёт на effort %s, а settings.json задаёт %s" % (effort, differs)
    return out


# --- CLI -----------------------------------------------------------------------------------------


def session_arg(value):
    if not SESSION_RE.fullmatch(value):
        raise argparse.ArgumentTypeError("not a session id: %r" % value)
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(prog="usage.py", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p_quota = sub.add_parser("quota", help="pool decision for the next dispatch")
    p_quota.add_argument("--json", action="store_true")
    p_quota.add_argument("--model", help="model of the dispatch; selects the per-model weekly buckets")
    p_context = sub.add_parser("context", help="context fill of one session")
    p_context.add_argument("--session", required=True, type=session_arg)
    p_context.add_argument("--json", action="store_true")
    p_line = sub.add_parser("line", help="UserPromptSubmit output; updates the delivered-threshold state")
    p_line.add_argument("--session", required=True, type=session_arg)
    args = parser.parse_args(argv)

    if args.command == "quota":
        answer = quota(args.model)
        print(json.dumps(answer, ensure_ascii=False) if args.json else quota_text(answer))
    elif args.command == "context":
        answer = context(args.session)
        if args.json:
            print(json.dumps(answer, ensure_ascii=False))
        elif not answer["known"]:
            print("context: unknown (%s)" % answer["why"])
        elif answer["used_pct"] is None:
            print("context: %s tokens of unknown window, observed %d s ago" % (answer["tokens"], answer["age_seconds"]))
        else:
            print("context: %s, observed %d s ago" % (context_text(answer), answer["age_seconds"]))
    else:
        out, commit = line(args.session)
        if out is not None:
            print(json.dumps(out, ensure_ascii=False), flush=True)
        commit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
