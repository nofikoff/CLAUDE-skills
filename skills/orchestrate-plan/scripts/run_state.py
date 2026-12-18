#!/usr/bin/env python3
"""Where an /orchestrate-plan run stands, computed from the plan, git and the state file.

Usage:  run_state.py status --plan <path> --state <path>      (cwd: the repo root)

Read-only. Prints one JSON object: next_action (the table of ../SKILL.md §L1), done {step: {source, shas}},
reverted, unrecorded and unverified [{step_id, shas}] (unverified skips the shas in verified and verify_skipped),
drift [{sha, subject}], reopen_lines (closed Session Map lines holding an undone step), bundle (first open line,
undone steps only, all_done; null when none is open), missing_from_map, review_stale, warnings.
Exit 2 on bad arguments or an unreadable file. A stop is a value of `next_action`, not an exit.

Step truth lives here and not in the orchestrator's prose because prose cannot be tested, and
the Progress Log alone cannot answer it: a commit can land without an entry (a truncated
envelope, an interrupted run), and a `git revert` cannot retract one. Why a marker wins over an
entry, and why the entry still counts without a marker: docs/adr/adr-025-step-truth-from-git-markers.md.
"""
import argparse
import json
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


class Failure(Exception):
    pass


def norm(step_id):
    """A Session Map or Progress Log may write a pattern-3/6 id with its `S`."""
    return re.sub(r"^S(?=\d)", "", step_id.strip())


def parse_plan(text):
    steps, map_rows, logged = [], [], set()
    section, fence, meta, current = "", False, False, None
    for line in text.splitlines():
        if line.startswith("```"):
            fence = not fence
            continue
        if fence:
            continue
        if line.startswith("## "):
            section = line.strip()
        if section == "## Session Map":
            m = MAP_LINE.match(line)
            if m:
                ids = m.group(3).split(" — ")[0]
                map_rows.append({"closed": m.group(1) != " ", "session_id": m.group(2), "ids": ids})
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
                    current = {"id": m.group(1), "skip": False}
                    steps.append(current)
                    break
    return steps, map_rows, logged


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
        steps, map_rows, logged = parse_plan(fh.read())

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
            bundle = {"session_id": row["session_id"], "steps": remaining, "all_done": not remaining}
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


def main(argv):
    parser = argparse.ArgumentParser(prog="run_state.py")
    commands = parser.add_subparsers(dest="command", required=True)
    cmd = commands.add_parser("status")
    cmd.add_argument("--plan", required=True)
    cmd.add_argument("--state", required=True)
    args = parser.parse_args(argv)

    try:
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
