#!/usr/bin/env python3
"""Where an /orchestrate-plan run stands, and how its plan is packed into a Session Map.

Usage:  run_state.py status --plan <path> --state <path>      (cwd: the repo root)
        run_state.py pack --plan <path> --for bundle|session --target <K>
                          [--alone <ids>] [--split-before <ids>] [--only <ids>]

Both are read-only. Exit 2 on bad arguments, an unreadable file or a plan that cannot be packed.

`status` prints one JSON object: next_action (the table of ../SKILL.md §L1), done {step: {source, shas}},
reverted, unrecorded and unverified [{step_id, shas}] (unverified skips the shas in verified and verify_skipped),
drift [{sha, subject}], reopen_lines (closed Session Map lines holding an undone step), bundle (first open line,
undone steps only, their total_kb, all_done; null when none is open), missing_from_map, review_stale, warnings.
A stop is a value of `next_action`, not an exit.

`pack` prints the `## Session Map` section to write, then `steps:` (id=weight, skipped ids), `bundling:` and
`warning:` lines. A map with no `packed-for` marker, or with the marker asked for, prints `map: as-is` instead of
a section. A map packed for another window keeps its `[x]` lines and repacks its `[ ]` steps, less those the
Progress Log lists as completed. `--alone`: these steps share a line with nobody. `--split-before`: a new line
starts at each of these. `--only`: just the lines for these steps, numbered after the last one of the map.

Step truth lives here and not in the orchestrator's prose because prose cannot be tested, and
the Progress Log alone cannot answer it: a commit can land without an entry (a truncated
envelope, an interrupted run), and a `git revert` cannot retract one. Why a marker wins over an
entry, and why the entry still counts without a marker: docs/adr/adr-025-step-truth-from-git-markers.md.
"""
import argparse
import json
import math
import os
import re
import subprocess
import sys

HEADINGS = [re.compile(p) for p in (
    r"^### Step (\d+(?:\.\d+)*): (.+)$",
    r"^### Step (\d+(?:\.\d+)*)\. (.+)$",
    r"^### S(\d+(?:\.\d+)*)[\.:] (.+)$",
    r"^### (\d+(?:\.\d+)*)[\.:] (.+)$",
    r"^## Step (\d+(?:\.\d+)*): (.+)$",
    r"^## S(\d+(?:\.\d+)*)[\.:] (.+)$",
)]
MAP_LINE = re.compile(r"^- \[([ xX])\]\s+(\S+)(?:\s+\(~[^)]*\))?\s+Steps?\s+(.+)$")
COMPLETED = re.compile(r"^\*\*Completed steps:\*\*\s*(.*)$")
MARKER = re.compile(r"\[plan: ([^\]]+)\]\s*$")
REVERTS = re.compile(r"^This reverts commit ([0-9a-f]{7,40})", re.M)
PACKED_FOR = re.compile(r"packed-for:\s*(\w+)\s+(\d+)K\b")

# Thousands of tokens a step is expected to take. The only home of these numbers and conditions.
HEAVY, MEDIUM, LIGHT = 120, 70, 30
HEAVY_WORDS = re.compile(r"\b(?:refactor|migration|audit|investigate|sweep)s?\b", re.I)
FILE_NAME = re.compile(
    r"(?<![\w.@$*\[\]/~}-])(?:"
    r"(?:[\w.@$*\[\]/~-]|\{[^{}\s]*\})+(?<=[\w*}\]])\.(?:php|jsx?|tsx?|mjs|cjs|vue|py|go|kt|swift|sh|md|json|ya?ml"
    r"|toml|xml|neon|ini|conf|tf|sql|csv|txt|html|s?css|lock)\b(?!\()"
    r"|(?:[\w.@$*\[\]~-]*/)*(?:Dockerfile|Makefile|\.env(?:\.\w+)*|\.(?:git|docker)ignore)(?![\w/-]))")
NOT_FILES = {"Next.js", "Node.js", "Nuxt.js", "Vue.js"}


class Failure(Exception):
    pass


def norm(step_id):
    """A Session Map or Progress Log may write a pattern-3/6 id with its `S`."""
    return re.sub(r"^S(?=\d)", "", step_id.strip())


def parse_plan(text):
    """`notes`: what the Session Map section holds besides its lines — the packed-for marker, or a line nobody can read."""
    steps, map_rows, logged, notes = [], [], set(), []
    section, fence, meta, current = "", False, False, None
    for line in text.splitlines():
        if line.startswith("```") or fence:
            if line.startswith("```"):
                fence = not fence
            if current is not None:
                current["body"].append(line)
            continue
        if line.startswith("## "):
            section = line.strip()
        if section == "## Session Map":
            m = MAP_LINE.match(line)
            if m:
                ids = m.group(3).split(" — ")[0]
                map_rows.append({"closed": m.group(1) != " ", "session_id": m.group(2), "ids": ids, "raw": line})
            elif line.strip() and not line.startswith("## "):
                notes.append(line)
            continue
        if section == "## Progress Log":
            m = COMPLETED.match(line)
            if m:
                logged.update(norm(i) for i in m.group(1).split(",") if i.strip())
            continue
        if "<!-- plan-meta:" in line:
            meta = True
            continue
        if meta:
            if "-->" in line:
                meta = False
            elif current is not None and re.match(r"^skip:\s*true\b", line):
                current["skip"] = True
            continue
        if line.startswith("#"):
            current = None
            for pattern in HEADINGS:
                m = pattern.match(line)
                if m:
                    current = {"id": m.group(1), "skip": False, "body": []}
                    steps.append(current)
                    break
        elif current is not None:
            current["body"].append(line)
    return steps, map_rows, logged, notes


def weigh(step):
    """`body` holds no plan-meta: the paths and commands there are declarations, not work the step describes."""
    body = "\n".join(step["body"]).strip()
    fence = re.compile(r"^[ \t]*```.*?(?:^[ \t]*```|\Z)", re.M | re.S)
    prose = re.sub(r"https?://\S+", " ", fence.sub(" ", body))
    names = {re.sub(r"^(?:\*\*(?!/)|\[)*(?:\./)?", "", n) for n in FILE_NAME.findall(prose)} - NOT_FILES
    # A bare name is the same file as a path ending in it; `{A,B}.vue` names two.
    names = [n for n in names if not any(other.endswith("/" + n) for other in names)]
    files = sum(math.prod(group.count(",") + 1 for group in re.findall(r"\{[^{}]*\}", n)) for n in names)
    words = re.sub(r"\S*/\S*", " ", FILE_NAME.sub(" ", prose))
    lines = len(body.splitlines())
    if lines > 120 or files > 3 or HEAVY_WORDS.search(words):
        return HEAVY
    if lines >= 30 or fence.search(body) or files:
        return MEDIUM
    return LIGHT


def expand_ids(spec, steps):
    """`<ids>` is a comma list; an inclusive `A-B` means every non-skipped step between them."""
    order = [s["id"] for s in steps]
    live = {s["id"] for s in steps if not s["skip"]}
    out = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = (norm(x) for x in part.split("-", 1))
            if a in order and b in order:
                out += [i for i in order[order.index(a):order.index(b) + 1] if i in live]
                continue
        out.append(norm(part))
    return out


def git(*args, check=True):
    r = subprocess.run(["git", *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise Failure(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r


def is_ancestor(sha, head):
    return git("merge-base", "--is-ancestor", sha, head, check=False).returncode == 0


def read_commits(base):
    """Oldest first, so a revert is always met after its target."""
    # quotePath off: a quoted non-ASCII path never equals the plan's, and a plan-only commit reads as drift.
    out = git("-c", "core.quotePath=false", "log", "--reverse", "--topo-order", "--name-only",
              "--format=%x1e%H%x00%s%x00%b%x00", f"{base}..HEAD").stdout
    commits = []
    for record in out.split("\x1e")[1:]:
        sha, subject, body, files = record.split("\x00", 3)
        commits.append({"sha": sha, "subject": subject, "body": body,
                        "files": [f for f in files.splitlines() if f]})
    return commits


def plan_slug(path):
    stem = os.path.splitext(os.path.basename(path))[0].lower()
    return re.sub(r"[^a-z0-9]+", "-", stem).strip("-")


def classify(commit, step_ids, slug, plan_rel):
    """First match decides, in this order; a revert carries its target's marker."""
    if REVERTS.search(commit["body"]):
        return "revert"
    marker = MARKER.search(commit["subject"])
    if marker:
        value = marker.group(1).strip()
        if value in ("orchestrator", "review", slug):
            return "orchestrator"
        if norm(value) in step_ids:
            return "step"
    if commit["files"] and all(f == plan_rel for f in commit["files"]):
        return "plan"
    return "drift"


def replay(commits, step_ids, slug, plan_rel):
    """Walk history: `live` ends up as the step commits nothing has undone."""
    kinds, step_of, targets, live, ever = {}, {}, {}, {}, set()

    def resolve(prefix):
        return next((sha for sha in kinds if sha.startswith(prefix)), None)

    def undo(sha):
        if sha in step_of:
            live.pop(sha, None)
        elif sha in targets:
            redo(targets[sha])

    def redo(sha):
        if sha in step_of:
            live[sha] = step_of[sha]
        elif sha in targets:
            undo(targets[sha])

    def plan_rooted(sha):
        """A revert chain that ends on a step commit belongs to the plan."""
        while sha in targets:
            sha = targets[sha]
        return sha in step_of

    for c in commits:
        sha, kind = c["sha"], classify(c, step_ids, slug, plan_rel)
        kinds[sha] = kind
        if kind == "step":
            step_id = norm(MARKER.search(c["subject"]).group(1))
            step_of[sha], live[sha] = step_id, step_id
            ever.add(step_id)
        elif kind == "revert":
            target = resolve(REVERTS.search(c["body"]).group(1))
            if target and (target in step_of or target in targets):
                targets[sha] = target
                undo(target)
            if not (target and plan_rooted(target)):
                kinds[sha] = "drift"
                targets.pop(sha, None)
    return kinds, live, ever


def review_stale(sha, head):
    if not sha:
        return False
    if git("cat-file", "-e", f"{sha}^{{commit}}", check=False).returncode != 0:
        return True
    subjects = git("log", "--format=%s", f"{sha}..{head}").stdout.splitlines()
    return any(not s.rstrip().endswith("[plan: orchestrator]") for s in subjects)


def status(plan_path, state):
    with open(plan_path, encoding="utf-8") as fh:
        steps, map_rows, logged, _ = parse_plan(fh.read())

    head = git("rev-parse", "HEAD").stdout.strip()
    warnings = []
    base = state.get("base_sha")
    if not base:
        base = head
        warnings.append("state без base_sha: начальным commit принят HEAD, commit до него не определяются")

    result = {
        "next_action": "stop_base_missing", "done": {}, "reverted": [], "unrecorded": [], "unverified": [],
        "drift": [], "reopen_lines": [], "bundle": None, "missing_from_map": [], "review_stale": False,
        "warnings": warnings,
    }
    if not is_ancestor(base, head):
        return result

    toplevel = git("rev-parse", "--show-toplevel").stdout.strip()
    plan_rel = os.path.relpath(os.path.realpath(plan_path), os.path.realpath(toplevel))
    all_ids = {s["id"] for s in steps}
    live_ids = [s["id"] for s in steps if not s["skip"]]

    commits = read_commits(base)
    kinds, live, ever = replay(commits, all_ids, plan_slug(plan_path), plan_rel)

    done, reverted = {}, []
    for step_id in live_ids:
        shas = [c["sha"] for c in commits if live.get(c["sha"]) == step_id]
        if shas:
            done[step_id] = {"source": "git", "shas": shas}
        elif step_id in ever:
            reverted.append(step_id)
        elif step_id in logged:
            done[step_id] = {"source": "log", "shas": []}

    judged = list(state.get("verified") or {}) + list(state.get("verify_skipped") or [])
    unrecorded, unverified = [], []
    for step_id, record in done.items():
        if record["source"] != "git":
            continue
        if step_id not in logged:
            unrecorded.append({"step_id": step_id, "shas": record["shas"]})
        owed = [sha for sha in record["shas"] if not any(sha.startswith(j) for j in judged)]
        if owed:
            unverified.append({"step_id": step_id, "shas": owed})

    floor = state.get("drift_floor_sha") or base
    if not is_ancestor(floor, head):
        floor = base
    window = set(git("rev-list", f"{floor}..{head}").stdout.split())
    drift = [{"sha": c["sha"], "subject": c["subject"]} for c in commits
             if c["sha"] in window and kinds[c["sha"]] == "drift"]

    mapped, bundle, reopen = set(), None, []
    for row in map_rows:
        ids = expand_ids(row["ids"], steps)
        mapped.update(ids)
        if row["closed"]:
            if any(i in reverted for i in ids):
                reopen.append(row["session_id"])
        elif bundle is None:
            remaining = [i for i in ids if i in live_ids and i not in done]
            total = sum(weigh(s) for s in steps if s["id"] in remaining)
            bundle = {"session_id": row["session_id"], "steps": remaining, "total_kb": total,
                      "all_done": not remaining}
    missing = [i for i in live_ids if i not in done and i not in mapped]

    if drift:
        action = "stop_drift"
    elif unrecorded:
        action = "record"
    elif unverified:
        action = "verify"
    elif reopen:
        action = "reopen_line"
    elif bundle and bundle["all_done"]:
        action = "close_line"
    elif bundle:
        action = "dispatch"
    elif missing:
        action = "extend_map"
    else:
        action = "phase3"

    result.update(next_action=action, done=done, reverted=reverted, unrecorded=unrecorded, unverified=unverified,
                  drift=drift, reopen_lines=reopen, bundle=bundle, missing_from_map=missing,
                  review_stale=review_stale(state.get("last_review_sha"), head))
    return result


def greedy(items, target, alone, split_before):
    """`items` are (step_id, weight) in the order they run."""
    lines, cur = [], []
    for step_id, weight in items:
        full = sum(w for _, w in cur) + weight > target
        if cur and (full or step_id in alone or step_id in split_before or cur[-1][0] in alone):
            lines.append(cur)
            cur = []
        cur.append((step_id, weight))
    if cur:
        lines.append(cur)
    return lines


def pack(plan_path, window, target, alone=(), split_before=(), only=()):
    with open(plan_path, encoding="utf-8") as fh:
        steps, rows, logged, notes = parse_plan(fh.read())
    if not steps:
        raise Failure("в плане нет ни одного шага с каноническим заголовком")
    live = [(s["id"], weigh(s)) for s in steps if not s["skip"]]
    weight = dict(live)
    skipped = [s["id"] for s in steps if s["skip"]]
    summary = "steps: " + ", ".join(f"{i}={w}K" for i, w in live)
    if skipped:
        summary += " | skip: " + ", ".join(skipped)

    marker = next((n for n in notes if "packed-for" in n), None)
    packed = PACKED_FOR.search(marker) if marker else None
    if marker and not packed:
        raise Failure(f"не читается маркер карты: {marker.strip()}")
    mapped = {i for row in rows for i in expand_ids(row["ids"], steps)}
    missing = [i for i, _ in live if i not in mapped and i not in logged]
    warnings, kept = [], []

    if only:
        items = [(i, weight[i]) for i in only if i in weight]
        kept_rows, first_open = rows, not any(not r["closed"] for r in rows)
    elif not rows:
        items, kept_rows, first_open = live, [], True
    elif not packed or (packed.group(1), int(packed.group(2))) == (window, target):
        reason = "упакована под это окно" if packed else "нет packed-for, карта написана вручную"
        out = [f"map: as-is — {reason}", summary]
        if missing:
            out.append("warning: шагов нет в карте: " + ", ".join(missing))
        return "\n".join(out)
    else:
        unread = [n for n in notes if n.startswith("- [")]
        if unread:
            raise Failure(f"не читается строка карты: {unread[0]}")
        # Map order, not document order: a line order chosen for a dependency survives the repack.
        wanted = dict.fromkeys(i for r in rows if not r["closed"] for i in expand_ids(r["ids"], steps))
        items = [(i, weight[i]) for i in wanted if i in weight and i not in logged]
        dropped = [i for i in wanted if i not in weight and i not in skipped]
        if dropped:
            warnings.append("шагов из карты нет в плане: " + ", ".join(dropped))
        if missing:
            warnings.append("шагов нет в карте: " + ", ".join(missing))
        extra = [n for n in notes if n != marker]
        if extra:
            warnings.append(f"в секции карты есть другой текст, сохрани его: {extra[0].strip()}")
        kept_rows, first_open = [r for r in rows if r["closed"]], True
        kept = [r["raw"] for r in kept_rows]

    being_packed = {i for i, _ in items}
    for option, ids in (("--only", only), ("--alone", alone), ("--split-before", split_before)):
        unknown = [i for i in ids if i not in being_packed]
        if unknown:
            raise Failure(f"{option}: шаг не упаковывается этим вызовом: {', '.join(unknown)}")

    number = max((int(n) for r in kept_rows for n in re.findall(r"\d+", r["session_id"])), default=0)
    lines = greedy(items, target, set(alone), set(split_before))
    new = []
    for offset, line in enumerate(lines, 1):
        total, ids = sum(w for _, w in line), ", ".join(i for i, _ in line)
        current = " — **current**" if first_open and offset == 1 else ""
        new.append(f"- [ ] S{number + offset} (~{total}K) Steps {ids}{current}")

    total = sum(w for _, w in items)
    out = new if only else ["## Session Map", f"<!-- packed-for: {window} {target}K -->", "", *kept, *new]
    out = [*out, "", summary,
           f"bundling: Σ={total}K, target={target}K, expected≈{-(-total // target)}, actual={len(lines)}"]
    return "\n".join(out + [f"warning: {w}" for w in warnings])


def id_list(text):
    return [norm(i) for i in text.split(",") if i.strip()]


def kilo(text):
    value = int(re.sub(r"[Kk]$", "", text))
    if value <= 0:
        raise ValueError(text)
    return value


def main(argv):
    parser = argparse.ArgumentParser(prog="run_state.py")
    commands = parser.add_subparsers(dest="command", required=True)
    cmd = commands.add_parser("status")
    cmd.add_argument("--plan", required=True)
    cmd.add_argument("--state", required=True)
    cmd = commands.add_parser("pack")
    cmd.add_argument("--plan", required=True)
    cmd.add_argument("--for", dest="window", choices=("bundle", "session"), required=True)
    cmd.add_argument("--target", type=kilo, required=True, help="thousands of tokens: 600 or 600K")
    for option in ("--alone", "--split-before", "--only"):
        cmd.add_argument(option, type=id_list, default=[], help="comma list of step ids")
    args = parser.parse_args(argv)

    try:
        if args.command == "pack":
            print(pack(args.plan, args.window, args.target, args.alone, args.split_before, args.only))
            return 0
        with open(args.state, encoding="utf-8") as fh:
            state = json.load(fh)
        result = status(args.plan, state)
    except (OSError, ValueError, Failure) as e:
        print(f"run_state.py: {e}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
