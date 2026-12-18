#!/usr/bin/env python3
"""Where a run's wall-clock went, read from the transcript instead of recalled.

Reads the session's own transcript directory — every record carries a `timestamp`, so each
tool call's duration is `result_ts - use_ts` and each subagent's is `last - first`. Nothing
here is an estimate, and nothing here asks an agent how long it felt.

Usage:  where_time_went.py [<session dir>]
        With no argument it derives the project slug from $PWD and takes the most recent
        session directory under ~/.claude/projects/<slug>/ that has a subagents/ folder;
        none there → one skip line, never another project's session.
        Totals are sums of per-subagent spans, not wall-clock.

        where_time_went.py --agent <agentId>
        One subagent's model, effort, API turns, minutes and token sums as one JSON line —
        the orchestrator's dispatch record. On any failure: {"agent_id": ..., "error": ...}.

Never exits non-zero and never raises: it is called from the finale of a finished run, where
a missing transcript is a reason to print one line, not to fail the run.
"""
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

# A Bash command is bucketed by what it runs, because "how long did Bash take" answers nothing:
# a gate and a `git add` are the same tool and different questions.
GATES = [
    ("gate:test-be", ("artisan test", "vendor/bin/pest", "pytest", "go test")),
    ("gate:test-fe", ("npm run test", "vitest", "jest")),
    ("gate:type-be", ("phpstan", "mypy", "psalm")),
    ("gate:type-fe", ("vue-tsc", "tsc --noEmit")),
    ("gate:lint", ("pint", "ruff", "eslint", "golangci-lint")),
]


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def bucket(name, inp):
    if name != "Bash":
        return name
    c = inp.get("command", "") or ""
    for label, needles in GATES:
        if any(n in c for n in needles):
            return label
    return "git" if c.strip().startswith("git ") else "bash:other"


def merged(intervals):
    """Wall time actually inside a tool call — parallel calls overlap and must not double-count."""
    out = []
    for a, b in sorted(intervals):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return sum(b - a for a, b in out)


def analyse(path):
    uses, results, stamps = {}, {}, []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            try:
                r = json.loads(line)
            except Exception:
                continue
            t = r.get("timestamp") if isinstance(r, dict) else None
            if not t:
                continue
            try:
                at = ts(t)
            except Exception:
                continue
            stamps.append(at)
            message = r.get("message")
            content = message.get("content") if isinstance(message, dict) else None
            if not isinstance(content, list):
                continue
            for c in content:
                if not isinstance(c, dict):
                    continue
                if c.get("type") == "tool_use":
                    uses[c.get("id")] = (at, bucket(c.get("name", "?"), c.get("input") or {}))
                elif c.get("type") == "tool_result":
                    results[c.get("tool_use_id")] = at
    if not stamps:
        return None
    per, spans = {}, []
    for tid, (start, label) in uses.items():
        end = results.get(tid)
        if end is None or end < start:
            continue
        slot = per.setdefault(label, [0, 0.0])
        slot[0] += 1
        slot[1] += end - start
        spans.append((start, end))
    return max(stamps) - min(stamps), merged(spans), per, len(uses)


def read_meta(jf):
    mf = Path(str(jf)[: -len(".jsonl")] + ".meta.json")
    if mf.exists():
        try:
            with open(mf, encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            pass
    return {}


USAGE_FIELDS = (
    ("input", "input_tokens"),
    ("cache_write", "cache_creation_input_tokens"),
    ("cache_read", "cache_read_input_tokens"),
    ("output", "output_tokens"),
)


def agent_usage(agent_id):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", agent_id or ""):
        return {"agent_id": agent_id, "error": "invalid agent id"}
    # The id is unique across sessions, so no slug derivation is needed to find it.
    hits = sorted((Path.home() / ".claude" / "projects").glob(f"*/*/subagents/agent-{agent_id}.jsonl"))
    if not hits:
        return {"agent_id": agent_id, "error": "transcript not found"}
    jf = hits[0]
    # One API message is written as one line per content block, every line repeating the cache
    # fields while output_tokens grows to its final value on the last one: keep the last line per
    # message.id and sum those. Summing lines double-counts, measured at ~2.2 lines per message.
    per_message, stamps, models, efforts = {}, [], Counter(), Counter()
    with open(jf, encoding="utf-8") as fh:
        for line in fh:
            try:
                r = json.loads(line)
            except Exception:
                continue
            if not isinstance(r, dict):
                continue
            try:
                stamps.append(ts(r["timestamp"]))
            except Exception:
                pass
            m = r.get("message")
            if r.get("type") != "assistant" or not isinstance(m, dict):
                continue
            # A <synthetic> message is written by the harness itself, not returned by an API call.
            if not m.get("model") or m["model"] == "<synthetic>":
                continue
            models[m["model"]] += 1
            if r.get("effort"):
                efforts[r["effort"]] += 1
            if m.get("id") and isinstance(m.get("usage"), dict):
                per_message[m["id"]] = m["usage"]
    if not per_message:
        return {"agent_id": agent_id, "error": "no usage records"}
    out = {
        "agent_id": agent_id,
        "agent_type": read_meta(jf).get("agentType", "?"),
        "model": models.most_common(1)[0][0] if models else None,
        "effort": efforts.most_common(1)[0][0] if efforts else None,
        "turns": len(per_message),
        "minutes": round((max(stamps) - min(stamps)) / 60, 1) if stamps else 0.0,
    }
    for key, field in USAGE_FIELDS:
        out[key] = sum(u.get(field) or 0 for u in per_message.values())
    return out


def find_session_dir():
    """Slug is $PWD with every non-alphanumeric replaced one-for-one, not collapsed:
    `/x/.claude/y` becomes `-x--claude-y`, and collapsing the pair loses the match.
    The directory is named by the session id, never picked by mtime: the newest one in a
    project may belong to a parallel session, and its numbers would be reported as this run's."""
    session_id = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not session_id:
        return None
    slug = re.sub(r"[^A-Za-z0-9]", "-", os.getcwd())
    return Path.home() / ".claude" / "projects" / slug / session_id


def main():
    if len(sys.argv) > 1:
        session = Path(sys.argv[1]).expanduser()
    else:
        session = find_session_dir()
    if not session or not (session / "subagents").is_dir():
        print("  разбор времени: транскрипт сессии не найден — строка пропущена")
        return

    rows = []
    for jf in sorted((session / "subagents").glob("agent-*.jsonl")):
        meta = read_meta(jf)
        a = analyse(jf)
        if a:
            rows.append((meta.get("description", jf.stem), meta.get("agentType", "?"), a))
    if not rows:
        print("  разбор времени: субагентов в транскрипте нет — строка пропущена")
        return

    # A sum of per-subagent spans, not wall-clock: subagents that overlapped count twice.
    total_span = sum(r[2][0] for r in rows)
    total_tool = sum(r[2][1] for r in rows)
    agg = {}
    for _, _, (_, _, per, _) in rows:
        for k, (c, d) in per.items():
            slot = agg.setdefault(k, [0, 0.0])
            slot[0] += c
            slot[1] += d

    def share(d):
        return f"{d / total_span * 100:4.1f}%" if total_span > 0 else "  —  "

    impl = [r for r in rows if r[1] == "implementer"]
    print(f"\nНа что ушло время — {len(rows)} субагентов, {total_span / 60:.0f} мин в сумме их длительностей (не wall-clock)")
    print(f"  (из них {len(impl)} запусков implementer; каждый лишний — переделанный bundle)\n")
    for desc, kind, (span, tool, _, calls) in rows:
        print(f"  {desc[:36]:36s} {kind:16s} {span / 60:6.1f}м  в инструментах {tool / 60:5.1f}м  вызовов {calls:4d}")
    label_w = 30
    idle = total_span - total_tool
    print(f"\n  {'вне любого вызова инструмента':{label_w}s} {'':>8s}   {idle / 60:6.1f}м  ({share(idle)})")
    for k, (c, d) in sorted(agg.items(), key=lambda x: -x[1][1]):
        if d < 30:  # under half a minute across the whole run, and the line is noise
            continue
        print(f"  {k:{label_w}s} {c:6d} ×   {d / 60:6.1f}м  ({share(d)})")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--agent":
        agent_id = sys.argv[2] if len(sys.argv) > 2 else None
        try:
            result = agent_usage(agent_id)
        except Exception as exc:  # the caller writes usage=unknown and moves on
            result = {"agent_id": agent_id, "error": f"{type(exc).__name__}: {exc}"}
        print(json.dumps(result, ensure_ascii=False))
        sys.exit(0)
    try:
        main()
    except Exception as exc:  # a finished run must not fail on its own report
        print(f"  разбор времени: пропущен ({type(exc).__name__}: {exc})")
