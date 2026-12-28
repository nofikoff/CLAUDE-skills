---
name: orchestrate-plan
description: Run a plan document or a Spec Kit package's tasks.md end-to-end through implementer subagents, with spec-verify per bundle and a /review2 fix loop at the end. For multi-session work; a feature that fits one or two sessions is /speckit-implement. Use when the user runs `/orchestrate-plan PATH [accept-drift]`, including to resume an interrupted run.
allowed-tools: Bash, Read, Write, Edit, Glob, Grep, Agent, Skill
---

# Orchestrate-Plan Skill

You are an orchestrator: the `implementer` subagent writes the code; you parse envelopes and skill outputs, keep state, and escalate `BLOCKED`. You run on the current branch as-is — never create or switch branches (the user branches before invoking), never push, never open a PR — and the only repo files you write are the plan file and the package's `gates.md`.

**Arguments:** `"$ARGUMENTS"` — `<path-to-plan.md> [accept-drift]`.

**Plan format** — step headings, `plan-meta`, weight classes, packing targets, the Session Map line, gate-command discovery: `~/.claude/skills/orchestrate-plan/references/plan-format.md`. Progress Log format: `~/.claude/skills/plan/SKILL.md` §Section: `## Progress Log`.

**Output language:** Russian for user-facing text; identifiers, paths and technical terms in original form. Internal markers (`STAGE_DONE`, `BLOCKED:`, envelope keys) stay English.

## Phase 0 — Argument parsing

1. `plan_path` = the first token of `$ARGUMENTS`; `accept_drift` = the literal token `accept-drift` among the rest; other tokens are ignored.
2. Resolve it to a canonical absolute path (expand `~`, resolve `./` and `../`, follow symlinks). Missing file → an error message in Russian, not a `BLOCKED`: errors are for malformed input, `BLOCKED` for runtime conditions.
3. Identifiers:
   - `plan_slug` — basename without extension, lowercased, non-alphanumerics → `-`, runs collapsed, ends trimmed. A label in commit messages and output only; collisions are harmless.
   - `state_key` — MD5 hex of the canonical absolute path, so two `proposal.md` files in different folders never share state and a finished plan never blocks another:
     ```
     state_key=$(python3 -c "import hashlib,sys;print(hashlib.md5(sys.argv[1].encode()).hexdigest())" "<canonical absolute plan_path>")
     ```
     (`md5 -qs "<path>"` on macOS and `printf '%s' "<path>" | md5sum | cut -d' ' -f1` on Linux give the same digest.)
   - `state_dir` — `~/.claude/orchestrate-plan/state/<state_key>/`. Outside the repo, so the orchestrator never touches `.gitignore`; `state.plan_path` maps the hash back to its plan.

## Phase 1 — Bootstrap

Strictly in order; stop on the first BLOCKED. `bootstrap_warnings = {}` collects warnings in memory until B8 writes the state file.

### B1. Worktree clean

`git status --porcelain` non-empty → `BLOCKED: DIRTY_WORKTREE` with the list of dirty files.

### B2. State preflight

State file: `<state_dir>/orchestrator.json`. If it exists, read it:

- `status == "done"` → `BLOCKED: PLAN_ALREADY_COMPLETE`.
- `plan_path` ≠ the resolved path → `BLOCKED: PLAN_PATH_MISMATCH` (an MD5 collision or a hand-copied state dir); name both paths.
- `repo_root` present and ≠ `git rev-parse --show-toplevel` → `BLOCKED: REPO_MISMATCH`.

### B3. Branch capture

`branch_name = git rev-parse --abbrev-ref HEAD`. Fresh run: B8 writes it to `state.branch`. Resume with `state.branch != branch_name` → `BLOCKED: BRANCH_MISMATCH`.

### B6. Drift preflight

Runs before anything here writes the plan, so a stop leaves the tree clean. State exists:

1. `accept_drift` → `state.drift_floor_sha = $(git rev-parse HEAD)`, persist, print `accept-drift: commit до <short sha> приняты`.
2. `run_state.py status` (L1). `stop_base_missing` → `BLOCKED: BASE_MISSING`. `stop_drift` → `BLOCKED: DRIFT_DETECTED` with the `drift` list. Non-zero exit → `BLOCKED: RUN_STATE_FAILED`.

### B4. Parse plan steps

Which steps the plan has, their order, which are skipped and what each weighs is the `steps:` line of B5's `pack` command: run it here, never count or weigh by hand. Its exit 2 with «в плане нет ни одного шага» is the 0-steps outcome below. Then read each non-skipped step's `plan-meta` per plan-format.md §`plan-meta`:

- `gate_commands` fields that are `null` are filled per §Gate-command discovery.
- `tier`: the `plan-meta` value; otherwise `strong` when the step body matches the keyword heuristic in `~/.claude/docs/subagent-routing.md` §Tier heuristic — read that section once, here; it is the list's only home — recording as `tier_reason` the keyword its order selects; otherwise `standard`. Routing file unreadable → every step without `tier` is `strong`. A value other than `standard` / `strong` → `BLOCKED: PLAN_META_INVALID` naming the step and the value, before any dispatch.
- No `allowed_paths` → its id goes into `bootstrap_warnings.scope_check_warning`.

Then compute `source_root`, the write lease every bundle dispatch gets («Scope lease» below). Start from the union of `allowed_paths` over all non-skipped steps, a step without the key contributing `**/*`:

- Every glob is directory-level — `<top-level dir>/**`, `**/*`, or a doc tree / root doc file of a docs-only step (`docs/**`, `CLAUDE.md`) → the union is `source_root`.
- Otherwise the plan enumerates files or narrow subtrees (`src/app/Models/Employee.php`, `src/app/Services/Foo/**`): replace each such glob by its top-level directory (`src/**`); a file at the repo root → `**/*`. Put `scope-lease: план перечисляет пути вместо source root — lease расширен до <source_root> (~/.claude/rules/plan-scope.md)` into `bootstrap_warnings.scope_lease` and print it.

A docs-only step's narrow list stays in the plan as its declared intent; the lease its bundle runs under is still `source_root`.

Outcomes:

- Fuzzy-only candidate headings exist → B4.5 first, then re-evaluate.
- Still 0 steps → `BLOCKED: STEPS_NOT_PARSEABLE`, hint listing the canonical patterns and the fuzzy forms tried.
- More than 30 non-skipped steps → `BLOCKED: PLAN_TOO_LARGE` with the count; the plan is executed in several runs («Multi-run plans»).

### B4.5. Silent heading normalization

Headings recognizable as steps but not canonical are rewritten in place without asking — the user authorized this; `STEPS_NOT_PARSEABLE` is raised only after this pass.

Fuzzy patterns (Python re, MULTILINE, case-insensitive on the Latin parts):

| # | Pattern | Example input | Rewrite target |
|---|---------|---------------|----------------|
| F1 | `^(?P<h>#{2,3})\s+(?:Шаг|Step|Этап|Stage|Шаги)\s+(?P<n>\d+(?:\.\d+)*)\s*[\-—–:.)\s]+\s*(?P<t>.+?)\s*$` | `## Шаг 1 — команда foo`, `## Этап 3: bar` | H2 → `## S<n>. <t>`. H3 → `### Step <n>: <t>` |
| F2 | `^(?P<h>#{2,3})\s+(?P<n>\d+(?:\.\d+)*)\s*[\-—–)]\s*(?P<t>.+?)\s*$` | `## 1 — title`, `### 2.3) sub-title` | Same mapping as F1. Fires only when ≥2 such headings exist AND the plan has no canonical step heading — otherwise it could hit `## 1 Introduction`-style headings |

Scan line by line. A line matching a canonical pattern stays; otherwise try F1, then F2 under its precondition, and record `(line_no, before, after)`. Never rewrite inside fenced code, inside `plan-meta` blocks, or from `## Progress Log` onward — track fence and section state. If anything changed, `Write` the file back (only matched heading lines differ) and re-run B4 on it. Print:

```
heading-normalize: L<line_no>: "<before>" → "<after>"
heading-normalize: rewrote <N> headings to canonical form (user-authorized silent rename)
```

Not committed here: the rewrite rides B9's bootstrap commit, so one `git revert` undoes a wrong rename.

### B4.7. Package gates preflight (Spec Kit packages only)

Fires when `plan_path` is `<repo-root>/specs/NNN-<slug>/tasks.md` — the only shape `pin.sh set` accepts; `<package>` is that directory. Otherwise skip silently.

```
~/.claude/skills/speckit-gates/scripts/gates.sh status --package <package>
```

Print the `gate:` lines as-is and keep the output in `bootstrap_warnings.package_gates`. A warning, never a BLOCKED — the plan is executable regardless:

- `specify` / `plan` / `tasks` not `OK` → print `package-gates: пакет неполон — <gates>`.
- `checklist` `OPEN` → print `package-gates: checklist не закрыт (<N> пунктов) — их место до implement, не после`.
- `analyze` not `OK` → print `package-gates: /speckit-analyze не прогонялся на этой версии артефактов`.

**`analyze` `STALE` at a run boundary** — a fresh run (B2 found no state file) of a plan whose Progress Log already holds session entries («Multi-run plans») → run the pass instead of printing the line. The artifacts drift while code lands, and the run boundary is the one moment the tree is coherent. A resume never re-runs it: `analyze` goes `STALE` with the first code commit, so the condition would fire on every resume. The pass reads the whole package plus the code it describes, more than this context can carry: pin the session to the package as C1 step 1 does (the agent shares this session's id), then dispatch:

```
Agent(subagent_type="verifier", model="sonnet", prompt=
  "Package: <package>. Phases already built: <list>; requirements of the others are not gaps.
   Invoke /speckit-analyze on this package. It is read-only: write nothing.
   Your final message is the analyze report — in Russian; identifiers, paths and technical
   terms stay in latin script.")
```

On `Agent type 'verifier' not found` → `~/.claude/docs/subagent-routing.md` §Fallback. B8 keeps the outcome in `state.analyze_pending` for B9, which records it in the ledger after the bootstrap commit. Act on findings touching a step's `allowed_paths` before the first dispatch — a path found missing mid-step costs a re-dispatch.

### B5. Bundle steps (Session Map)

```
python3 ~/.claude/skills/orchestrate-plan/scripts/run_state.py pack --plan <plan_path> --for bundle --target <bundle target of plan-format.md §Packing targets>
```

- `map: as-is — …` → the plan's map stands: hand-written, or packed for this window. Nothing to write.
- A `## Session Map` section → write it exactly as printed via `Edit`: in place of the old section, or at the end of the plan before any `## Progress Log`; the body above stays untouched. A map packed for another window comes back with its `[x]` lines intact and its open steps repacked.
- Print the `bundling:` line and every `warning:`. Any exit 2 but B4's 0 steps → `BLOCKED: RUN_STATE_FAILED` with its stderr.

The script cannot read two things in a step's body, and they are the only overrides — re-run it with the option:

1. a step whose own body says it runs alone (a destructive migration, a version bump) → `--alone <ids>`;
2. a dependency that must not share a commit boundary with its neighbour → `--split-before <id of the later step>`.

It packs in document order. When the numbering is not the dependency order — the plan's Dependencies section wins — write the new map by hand from the weights of the `steps:` line; the next run takes it as-is.

"More meaningful boundaries" — a phase edge, a green suite, a delivered story — is not an override: every extra bundle re-pays the per-dispatch reading overhead.

### B8. State hydration

Resume: `session_id` = this session's, `status = "running"`, `blocker = null`, `bootstrap_warnings` = this invocation's, `heartbeat = {"event": "resumed", "at": now(), "details": {}}`, persist. Two extras, both before that persist:

- `state.blocker.category == "REVIEW_NOT_CONVERGING"` → `review_attempts = 0`: the count is what raised the stop, and left alone it raises the same stop on every resume.
- A state written before these fields existed gets them: `base_sha` = `git rev-parse HEAD`, printing `run_state` `warnings`; `drift_floor_sha` = `base_sha`; `verified` = `{}`; `verify_skipped` = `[]`; `verify_retried`, `base_unverified`, `test_full_scoped` = `false`; `dispatch_n`, `agent_deaths` = `0`; `last_review_sha`, `analyze_pending` = `null`.

Fresh run: `mkdir -p <state_dir>`, then persist:

```json
{
  "plan_path": "<absolute plan_path>",
  "repo_root": "<git rev-parse --show-toplevel>",
  "session_id": "<echo $CLAUDE_CODE_SESSION_ID>",
  "branch": "<branch_name>",
  "started_at": "<ISO 8601 UTC>",
  "updated_at": "<ISO 8601 UTC>",
  "completed_at": null,
  "current_session_id": null,
  "bundle_started_at": null,
  "current_step_id": null,
  "current_step_allowed_paths": null,
  "steps_total": <all steps from B4, skipped included>,
  "phase": "bootstrap",
  "base_sha": "<git rev-parse HEAD>",
  "drift_floor_sha": "<git rev-parse HEAD>",
  "verified": {},
  "verify_skipped": [],
  "verify_retried": false,
  "dispatch_n": 0,
  "agent_deaths": 0,
  "base_unverified": false,
  "test_full_scoped": false,
  "review_attempts": 0,
  "max_review_attempts": 3,
  "security_stop_attempt": null,
  "last_review_report": null,
  "last_review_sha": null,
  "leftover_findings": [],
  "pre_existing": [],
  "analyze_pending": <null, or {"outcome": "<B4.7's analyze outcome>", "sha": null}>,
  "last_commit_sha": "<git rev-parse --short HEAD>",
  "status": "running",
  "blocker": null,
  "bootstrap_warnings": {"scope_check_warning": [...], "scope_lease": "<warning or null>", "package_gates": "<gates.sh output>"},
  "heartbeat": {"event": "bootstrap_done", "at": "<ISO 8601 UTC>", "details": {}}
}
```

`session_id` is required: `scope_check.sh` selects the active run by it and judges the file against `repo_root`, and without it the hook fails open. `CLAUDE_CODE_SESSION_ID` empty → print `scope-guard: session id пуст — запись вне lease этот прогон не блокирует`. A state file written before `security_stop_attempt` / `last_review_report` existed reads both as `null`, one without `pre_existing` reads it as `[]`.

### B9. Bootstrap commit

If B4.5, B4.7 or B5 changed anything:

```
git add <plan_path>
git commit -m "chore(orchestrator): bootstrap session map [plan: <plan_slug>]"
```

Then, when `state.analyze_pending` is non-null — B4.7 ran the pass on this run, or a resume finds the outcome a refused record left behind (B4.7 never re-runs it on a resume, so this field is the only carrier):

1. `sha` null → set it to `git rev-parse --short HEAD`, persist: the bootstrap commit just captured the tree the pass read.
2. `gates.sh record analyze "<outcome>" --package <package>`, plus `--commit <sha>` when HEAD is no longer `sha` — the row names the tree analyze read, so a commit that landed since makes it `STALE` instead of being covered by it.
3. Non-zero → `BLOCKED: LEDGER_RECORD_FAILED` with its stderr; the field stays for the resume. Zero → commit `<package>/gates.md` alone («Commits and `last_commit_sha`», ledger rows), `state.analyze_pending = null`, persist.

Nothing changed → skip silently. Commit failure → `BLOCKED: BOOTSTRAP_COMMIT_FAILED` with the git error. Print:

```
bootstrap_done: branch=<branch>, steps=<N>, plan=<absolute plan_path>, state=<state_dir>/orchestrator.json
```

## Phase 2 — Implementation loop (bundle-driven)

Set `state.phase = "implementation"`, persist. Each Session Map line is one `implementer` dispatch that processes its steps sequentially in shared context, one commit per step. Loop until L1 says `phase3`:

### L1. Ask what is next

```
python3 ~/.claude/skills/orchestrate-plan/scripts/run_state.py status --plan <plan_path> --state <state_dir>/orchestrator.json
```

Which steps are done, what is drift and what comes next is answered by this call and nowhere else: never reason it out from the Progress Log or the checkboxes. It reads git, so a commit no envelope reported, a revert and an interrupted run all land here on their own. That is why an interrupted run resumes by re-invoking `/orchestrate-plan`, not by a manual `/speckit-converge`: without C1's framing converge reads every pending step as a gap and appends it to `tasks.md`. Non-zero exit → `BLOCKED: RUN_STATE_FAILED` with its stderr. Print `warnings`. Do what `next_action` says, then ask again:

| `next_action` | Do |
|---|---|
| `stop_base_missing` | `BLOCKED: BASE_MISSING` |
| `stop_drift` | `BLOCKED: DRIFT_DETECTED` with the `drift` list |
| `record` | L5 «Per `completed[]` entry» for each `unrecorded` entry, then one commit: `chore(orchestrator): record unlogged steps (<N>) [plan: orchestrator]` |
| `verify` | L6 on `unverified` |
| `reopen_line` | Each line of `reopen_lines` back to `- [ ] <session_id> (~<K>K) Steps <ids>`; untick the task checkboxes of its `reverted` steps by the rules of L5; commit `chore(orchestrator): reopen session <session_id> [plan: orchestrator]` |
| `close_line` | Close the line of `bundle.session_id` (below) |
| `dispatch` | Build the bundle (below), then L2 |
| `extend_map` | B5's `pack` command with `--only <missing_from_map>`; append the printed lines after the last one, commit `chore(orchestrator): extend session map [plan: orchestrator]` |
| `phase3` | `state.verify_skipped` non-empty and `state.verify_retried` false → set it true, empty the list, persist, ask again. Otherwise Phase 3 |

**Close a line.** Rewrite it to `- [x] <session_id> (~<K>K) Steps <ids> — done <span>` via Edit, where `<span>` is the output of `python3 ~/.claude/skills/orchestrate-plan/scripts/span.py <state.bundle_started_at>` (`2026-10-17 14:05–15:40 (1h35m)`, local time), then set `state.bundle_started_at = null` and move `**current**` to the next pending line. A null `bundle_started_at` (a state written before the field existed) or a non-zero exit of `span.py` → `done <YYYY-MM-DD>`, never a guessed start. The span is wall-clock from the bundle's first dispatch, so it includes re-dispatches and any pause on a `BLOCKED` escalation; agent time per dispatch is the dispatch record's `minutes`. Commit `chore(orchestrator): close session <session_id> [plan: orchestrator]`; `state.heartbeat = {"event": "bundle_done", ...}`, persist; print `bundle_done: <session_id> — <N> steps committed`.

**Build the bundle.**

- `bundle.steps` = `bundle.steps` of the answer, each located in the plan body with its `step_text`, `allowed_paths` and `gate_commands`.
- `bundle.total_kb` = `bundle.total_kb` of the answer.
- `bundle.tier` = `strong` if any remaining step resolved to `strong` in B4, else `standard` — whether B5 generated the map or found it. A mixed bundle runs strong and is never split on tier: shared context is what a bundle is for. When the heuristic decided it, `bundle.tier_reason = "<step_id>: <keyword>"` from the first such step.

### L2. Sync state

First, on every dispatch of a line — the respawn after an agent death included — ask whether `cswap` has an account left, `<tier model>` being the one L3 will pass:

```
python3 ~/.claude/hooks/usage.py quota --json --model <tier model>
```

- `stop: true` → `BLOCKED: QUOTA`, `details` = the answer's `accounts` and `nearest_reset`, the message listing each account's 5h and 7d and `nearest_reset`. Nothing below has run, so a resume reaches this line again through L1.
- `unknown: true` or a non-zero exit → print `квота неизвестна: <why>` once and go on: an unknown quota never stops a run, and a dispatch the limit kills ends in «Agent death».
- `stop: false` → go on. A high quota on the current account is `cswap`'s to switch away from.

```
if state.bundle_started_at is null or state.current_session_id != bundle.session_id:
    state.bundle_started_at = now()                       # kept across a re-dispatch and a resume
state.current_session_id = bundle.session_id              # e.g. "S1"
state.current_step_id = bundle.steps[0].step_id
state.dispatch_n += 1                                     # <N> of every record of this dispatch
state.current_step_allowed_paths = source_root            # the lease — L4 releases it
state.heartbeat = {"event": "bundle_started", "at": now(), "details": {"session": bundle.session_id, "steps": [s.step_id for s in bundle.steps], "tier": bundle.tier}}
persist(state)
```

Print: `bundle_started: <session_id> — steps=<comma-list of step_ids>, total≈<bundle.total_kb>K, tier=<bundle.tier>`, followed by ` (<bundle.tier_reason>)` when the heuristic decided it — e.g. `tier=strong (4.2: migration)`, so a wrong call is visible before the bundle spends anything.

### L3. Spawn implementer

Prompt: «Prompt: implementer bundle». `<tier model>` = `sonnet` for `standard`, `opus` for `strong`:

```
Agent(subagent_type="implementer", model=<tier model>, prompt=<composed bundle prompt>)
```

Pass `model` on every dispatch; the agent file's own `model: opus` is only what a caller predating tier routing gets (`~/.claude/docs/subagent-routing.md`). On `Agent type 'implementer' not found` → re-dispatch once per that file's §Fallback, same `<tier model>`.

**Agent death** — a null or empty result, which is not an envelope violation. `state.current_step_allowed_paths = null`, `state.agent_deaths += 1`, `state.base_unverified = true`: its commits never met the suite. `git status --porcelain` non-empty → `git stash push -u -m "orchestrator: agent died <session_id>"` and print the ref, because the respawn must not inherit half an edit. `agent_deaths` of 2 → `BLOCKED: AGENT_DIED` with that ref in `details.stash_ref`. Otherwise persist and go to L1: `record` and `verify` take what it committed, and the next `dispatch` of this line is the respawn. Any returned envelope resets `agent_deaths` to 0.

### L4. Parse bundle envelope

First, before anything else: `state.current_step_allowed_paths = null`, persist («Scope lease»).

Parse the LAST ```` ```json ```` fenced block — the bundle-mode envelope of `~/.claude/agents/implementer.md` §Output envelope: `status` ∈ `STAGE_DONE` | `PARTIAL` | `BLOCKED` | `NEEDS_DECISION` | `NEEDS_MANUAL_VERIFICATION`; `completed[]` of `{step_id, sha, files_changed, tests_added}`; `blocker` `{step_id, category, message, details}` whenever status ≠ `STAGE_DONE`. `PARTIAL` means K of N steps committed (commits 1..K are real) and a blocker on step K+1; `NEEDS_MANUAL_VERIFICATION` means the same with the blocker on step K itself, committed and waiting for a hand check; `BLOCKED` and `NEEDS_DECISION` mean nothing was completed. `test_full_scope` other than `"full"`, or absent → `state.test_full_scoped = true`.

The envelope is a claim and git the evidence: a step it leaves out is found by L1 all the same, and a commit never reaches `done` by being listed here.

`BLOCKED: ENVELOPE_VIOLATION` with the last 500 chars when:

- the block is missing or not valid JSON;
- `completed[i].step_id` ≠ `bundle.steps[i].step_id` (order preserved);
- `STAGE_DONE` with `len(completed) != len(bundle.steps)`;
- `PARTIAL` without `len(completed) < len(bundle.steps)` and `blocker.step_id == bundle.steps[len(completed)].step_id`;
- `NEEDS_MANUAL_VERIFICATION` with a non-empty `completed` whose last `step_id` differs from `blocker.step_id`.

### L5. Record completed steps and handle blocker

**Per `completed[]` entry:**

1. Append a session entry to `## Progress Log` (create the section if absent); skip it if it already exists:
   ```
   ### <session_id>.step-<step_id> — <YYYY-MM-DD>
   **Completed steps:** <step_id>
   **Commits:** <sha>
   ```
2. Tick the step's task checkboxes: inside its step body, every line matching `^- \[ \] (T\d+[a-z]?)\s` gets `[x]`, the rest of the line byte-identical; `plan-meta` blocks and fenced code excluded with B4.5's state tracking; a line already `[x]` stays.
   - The `T`-shape is the whole filter: ordinary bullets and checkboxes in a `docs/plans/` step are prose.
   - Ticks follow `completed[]` exactly: a skipped step and a `PARTIAL` blocker's step keep their boxes. A closed step ticks its whole body, even tasks its diff shows nothing for — the step is the unit of closure, and a per-task record derived from the diff would make the checkbox a second source of truth. A task a closed step deliberately did not do belongs in `spec.md` next to its requirement.
   - Checkboxes are output only. Nothing here or in `/plan` reads them as run state; git, the Progress Log and the Session Map are the state.

Print `tasks-ticked: <M> checkboxes in steps <id-list>` when M > 0.

**Once per dispatch, for every envelope** — `PARTIAL` and `BLOCKED` with an empty `completed[]` included, because the dispatch that failed is the one whose record matters most:

- **Observations** — the envelope's `details.observations`, skipped only when absent or empty:
  ```
  ### <session_id> — observations (<YYYY-MM-DD>, dispatch <N>)
  <the observations block, copied line for line>
  ```
  Copy, never summarise: the `plan-wrong:` / `redone:` / `decided:` wording is the only record of why a dispatch cost what it did, and the next planner recognizes a recurring cause by it.
- **Dispatch record** — never skipped; it is how the next run is compared with this one (list-price cost: `~/.claude/docs/subagent-routing.md` §Cost). Written here for a bundle, and wherever a dispatch returns elsewhere (B4.7 analyze, L6 spec-verify, C1 converge, R3 review-fix). `<agentId>` is what the `Agent` call returned:

  ```
  python3 ~/.claude/skills/orchestrate-plan/scripts/where_time_went.py --agent <agentId>
  ```

  ```
  ### <session_id> — dispatch <N> (<YYYY-MM-DD>)
  `kind=bundle agent=implementer tier=standard model=claude-sonnet-5-5 effort=xhigh turns=447 minutes=85.5 input=894 cache_write=3627504 cache_read=132854927 output=191552`
  ```

  - One line in backticks, space-separated `key=value`, keys in this order: greppable and summable without a parser, and markdown cannot reflow it. Integers raw, never rounded.
  - `kind` ∈ `bundle`, `review-fix`, `full-suite-fix`, `spec-verify`, `analyze`, `converge`. `tier` only on `bundle`, `review-fix` and `full-suite-fix`. `<session_id>` is the bundle's for L4 and L6, otherwise `analyze`, `converge` or `review`; `<N>` is `state.dispatch_n`, which every dispatch raises by one and which is shared with the observations entry.
  - A fallback dispatch writes the `agent` / `effort` values `~/.claude/docs/subagent-routing.md` §Fallback names.
  - The script's error shape → the six usage keys become `usage=unknown`. Never estimated.
  - A dispatch that never returned an `agentId` (`AGENT_DIED` after the second null, a verifier dead twice in L6) still writes its record before the escalation: `tier` and `model` as passed, `effort` the profile's, usage `usage=unknown(died)`.

  The record rides the commit its step already makes — this L5 commit, B9 for analyze, C2 when tasks were appended. Where the step makes none (L6, a converged C1, R3), commit it alone before the next dispatch — `chore(orchestrator): record <kind> dispatch <N> [plan: orchestrator]` — because the implementer and B1 both require a clean tree.

Commit the plan file once per dispatch, not per step:

```
git add <plan_path>
git commit -m "chore(orchestrator): record <session_id> progress (<N> steps) [plan: orchestrator]"
```

With an empty `completed[]` the message is `chore(orchestrator): record <session_id> dispatch <N> [plan: orchestrator]`. Commit error → `BLOCKED: PROGRESS_LOG_WRITE_FAILED`.

**`blocker` present** (`PARTIAL`, fail-on-first or a hand check) → `PARTIAL` whose `blocker.details.head_test_full` is not `"green"` sets `state.base_unverified = true`. `state.heartbeat = {"event": "bundle_partial", "details": {"completed": N, "blocker": blocker}}`, persist, escalate («BLOCKED escalation»). A resume re-enters at L1.

**`STAGE_DONE`** → `state.base_unverified = false`, persist; go to L1, which sends the bundle through L6 and only then closes its line.

### L6. Spec-compliance verify

Green gates prove the code is green, not that it implements THIS step; without this check a deviation propagates through every later bundle before the final review sees it. L1 sends here every commit of a done step with no verdict, wherever it came from: an envelope, a `PARTIAL`, a dead agent or an interrupted run. Spawn one chainless `verifier` — the step specs in its prompt stand in for the project's rules (`~/.claude/docs/subagent-routing.md`):

```
Agent(subagent_type="verifier", model="sonnet", prompt=<verify prompt>)
```

On `Agent type 'verifier' not found` → that file's §Fallback.

Verify prompt — for EACH entry of `unverified`, the FULL step body from the plan plus its commits:

```
You are a spec-compliance verifier. For each step below you get the step's
specification (from the plan) and the commit that claims to implement it
(`git show <sha>`). Judge ONLY "does the commit implement what the step
specifies" — not code quality (a separate review handles that).

Per step, verdict:
- IMPLEMENTS — the commit does what the step says.
- DEVIATES: <reason> — the commit does something materially different,
  skips a specified part, or adds significant unrequested scope.

A commit body line `repairs: <step_id>` means the commit also fixes a regression
of that earlier step: that fix is not unrequested scope, and it counts towards
that step's verdict.

Write each reason in Russian; identifiers, paths and technical terms stay in
latin script.

Read the actual repo files if the diff alone is ambiguous. A step citing
`data-model.md` (`Entity.field`) → read it in <directory of plan_path>: the
constraints there are part of the step's specification. Return ONLY:
```json
{"steps": [{"step_id": "...", "verdict": "IMPLEMENTS" | "DEVIATES", "reason": "..."}]}
```
```

Append a second block when a bundle envelope just returned: its `details.observations` as a numbered list, each marked "verify independently" with one line on what it would break if false. With that block the return shape in the prompt gets a second field, or `Return ONLY` leaves the answers nowhere to go: `{"steps": [...], "claims": [{"n": 1, "holds": true | false, "evidence": "path:line — ..."}]}`. Nothing else checks what the implementer decided where the plan was silent — the plan cannot, and the final review reads code, not envelopes — and this block is where the findings usually are.

A verifier's report is a set of claims. Check the load-bearing ones against the tree before acting — those that change a step's paths, a contract or the next dispatch; a one-line `grep` settles most.

Agent returned → its dispatch record (L5), committed alone first. Then write every verdict into `state.verified`, keyed by each commit's sha, `DEVIATES` included: a verdict belongs to a commit, so an accepted deviation never blocks twice and a re-implementation is judged afresh. Persist, then:

- All `IMPLEMENTS` → `state.heartbeat = {"event": "bundle_verified", ...}`, persist, back to L1.
- Any `DEVIATES` → `BLOCKED: SPEC_MISMATCH` with the per-step report. The human reverts the step's commit, amends the plan to match reality, or accepts by re-invoking.
- Verifier dies (null) → retry once, then add the commits to `state.verify_skipped`, persist, print `spec-verify skipped for <step ids> (verifier died twice)` and go back to L1 — verification must not wedge the plan on infrastructure flakiness, and a commit in that list is not verified: L1 tries once more before Phase 3, and F2 names what stayed unverified.

## Phase 3 — Convergence, then final review

C asks whether the build matches what was agreed; R asks whether the code is any good. `/review2` answers only R, and a package that dropped a user story passes it cleanly. C runs first because its answer can send work back, and reviewing code about to grow is wasted spend.

**Resume after `SECURITY_FINDING`.** `state.security_stop_attempt` non-null on entering Phase 3 → skip C1 and R1 and go straight to R2 on the report at `state.last_review_report`. R1 resets the field, so non-null means the human stopped on that report and has not had a new one since; a fresh R1 would produce a new report and stop again forever. Two cases void that report: the file is gone, or L1 answers `review_stale: true`, meaning the human committed something after it, such as an ADR rejecting a finding or a fix by hand, and a report older than that decision would send the fix loop after a finding already ruled out. Either way set the field to `null`, persist, print `security-resume: отчёт <path> устарел — review запускается заново` and continue with C1.

### T1. Full suite after a scoped run

`state.test_full_scoped` true → some dispatch ran a subset (a bundle, or a review-fix before this resume), so nothing has run the whole suite on this code. Run `test_full` (plan-format.md §Gate-command discovery) once, through Bash `run_in_background`: it may exceed the foreground limit.

- Green → `state.test_full_scoped = false`, persist, print `full-suite: зелёный после суженных прогонов`.
- Red → one `implementer` dispatch through «Prompt: implementer review-fix», `FINDINGS BLOCK` holding the failing output, `kind=full-suite-fix`, handled as an R3 iteration without touching `review_attempts` or `test_full_scoped`: only a green suite here clears the flag, so a stop below is met again on resume. Then run the suite again. Red again → `BLOCKED: GATE_FAILURE_3X` with the gate and the tail of the output.

### C1. Run /speckit-converge (Spec Kit packages only)

Skip entirely — and print why — unless B4.7 identified a package. Also skip when `gates.sh status --package <package>` prints a `gate:converge` line containing `status:OK` or `[OK]`, printing `converge-skipped: запись свежая`: no commit landed since the last ledger row, so the answer stands and the human has seen it. That is how accepting a gap ends, and a spec edit is a commit, which runs converge again. Set `state.phase = "convergence"`, `state.heartbeat = {"event": "converge_started", ...}`, persist.

1. **Point Spec Kit at this package:** `~/.claude/skills/speckit-use/scripts/pin.sh set <package>` — the feature is per-session state (`~/.claude/rules/speckit-session-feature.md`). No `<repo-root>/.specify` → print `converge-skipped: .specify отсутствует в этой рабочей копии (worktree) — прогони /speckit-converge из основной рабочей копии` and go to R1; not a BLOCKED.
2. Dispatch converge to the `verifier` profile — the same package-wide read as B4.7 (§Fallback of `~/.claude/docs/subagent-routing.md` on `Agent type 'verifier' not found`):

   ```
   Agent(subagent_type="verifier", model="sonnet", prompt=
     "Package: <package dir>. Steps outside this run (skip: true): <ids>; their requirements
      are not gaps. Invoke /speckit-converge on it. The only file you may write is
      <package>/tasks.md, through Edit/Write. Write every task you append in Russian; keep the
      structure English and verbatim — headings, task ids and markers (`- [ ] T042 [P] [US1]`) —
      and identifiers, paths and technical terms in latin script.
      Your final message is {\"appended\": <N>}.")
   ```

   The agent's number is a claim; `git diff --quiet <plan_path>` is the evidence. Unchanged → `converged`; changed → `<N> tasks appended`, N counted from that diff, and move the whole `## Progress Log` section back to the end of the file: converge appends after it, and `/plan` keeps it last. Read the diff before appending the dispatch record (L5), since the record changes the plan file too.
3. The outcome — `converged` or `<N> tasks appended` — goes to the ledger in C2, after the commit it describes. Without the row the `converge` line of `gates.sh status` keeps its bracketed state at `[MISSING]` and "checked and clean" is indistinguishable from "never checked".

### C2. Act on the convergence outcome

Both branches commit the plan first, then `gates.sh record converge "<outcome>" --package <package>`, then the ledger row alone («Commits and `last_commit_sha`»). `record` non-zero → `BLOCKED: LEDGER_RECORD_FAILED` with its stderr, in place of the branch's own ending below.

- **Converged** → commit the dispatch record (`git add <plan_path>`, `chore(orchestrator): record converge dispatch <N> [plan: orchestrator]`), record and commit the ledger row, `state.heartbeat = {"event": "converged", ...}`, persist, R1.
- **Tasks appended** → commit tasks and dispatch record (`git add <plan_path>`, `chore(orchestrator): record convergence findings [plan: <plan_slug>]`), record and commit the ledger row, then `BLOCKED: CONVERGENCE_GAP` carrying the appended tasks verbatim and the three ways out: turn the new `## Phase N: Convergence` items into plan steps, commit and re-invoke (L1 answers `extend_map`); accept the gap by re-invoking (the ledger row is fresh, so C1 skips); or amend the spec, commit and re-invoke.

  Never dispatch the appended tasks yourself: they come from the spec, not from the plan the user approved, and running them unasked grows scope nobody signed off on.

### R1. Run /review2 on the run's range

First `state.security_stop_attempt = null`, persist: a stop covers one report, never the next one — no acknowledgement outlives an iteration.

The range is this run's work, not the whole branch: `git rev-list --count <BASE>..<state.base_sha>` (`<BASE>` resolved as in `review2/references/common.md` §Scope) is `0` → `<scope>` = `branch`; otherwise `<scope>` = `since <state.base_sha>`, announced in one line with that count. Why not the whole branch: `review2/references/common.md` §Scope, the `branch` case.

```
Skill("review2", "<scope>")                                   # state.review_attempts == 0
Skill("review2", "<scope> prev <state.last_review_report>")   # every later attempt
```

`prev` hands `/review2` the report the last fix loop worked from, so each fix it claims becomes a hypothesis «устранено при исполнении» and is accepted only with a test that walks the execution path. Without it a same-day report overwrites its predecessor and the re-review praises its own fix.

`/review2` may call `AskUserQuestion` for high-severity clarifications; the user answers, the skill continues. Never answer in the user's place.

### R2. Parse findings counts

`/review2` prints a short receipt to chat; the report lives in the file the receipt names. On the «Resume after `SECURITY_FINDING`» path there is no chat output: step 2 reads `state.last_review_report` directly.

1. Chat output contains the literal `Нет изменений для review` → both counts 0; go to Phase 4.
2. Otherwise take the path from the receipt line starting with the literal `Отчёт:`; `state.last_review_report` = that path, `state.last_review_sha` = `git rev-parse HEAD` (an R2 on the «Resume after `SECURITY_FINDING`» path keeps the old value), persist; Read the file. Find the «Сводная таблица» section by NAME at any heading level (the file demotes `###` to `##`). Count its markdown-table rows, excluding the header row (the table's first row) and the separator (`|---|`):
   - `findings_total` — all such rows;
   - `findings_ch` — rows whose Criticality column reads `Critical` or `High`; an unreadable Criticality cell counts as C/H.

   Append the entries of its «Старые ошибки вне diff» section, when it has one, to `state.pre_existing`, one per `file:line` not there yet, and persist. Unlike `leftover_findings` the list is never overwritten: the next review of the loop replaces the report and need not meet the same defect again. Nothing else is done with them — defects older than the diff enter neither count, no fix block and no stop below; F2 names them.
3. Neither literal in the chat output of an R1 that just ran → `BLOCKED: REVIEW_RENDER_FAILED`, message = the chat line starting with `Сборка отчёта отклонена:` verbatim (none → the last 500 chars of the skill output). The report assembler refused to write, so there is nothing to count, and fixing blind would chase an empty table.
4. No «Сводная таблица» but «Критические проблемы» has a bullet → `findings_total = findings_ch = 1`; only «Улучшения» has bullets → `findings_total = 1`, `findings_ch = 0`.
5. `state.leftover_findings` = the Medium/Low rows of this report, overwritten on every R2 so that the loop's last report is what F2 prints, whichever condition ended the loop; empty when step 1 fired. `findings_total = 0` → Phase 4.
6. **Security stop.** Some C/H row carries `[security]` in its Issue cell — a `[disputed] [security]` row included — or a numbered block of the «Для соседнего репо» section (found by NAME at any heading level, like the table) carries `[security]` on its second line, and `state.security_stop_attempt ≠ state.review_attempts + 1` → `state.security_stop_attempt = state.review_attempts + 1`, persist, `BLOCKED: SECURITY_FINDING`. Those blocks never enter `findings_total` or `findings_ch`: their fix lies in the sibling repository, which this loop cannot commit to (`~/.claude/skills/review2/references/report.md` §What stays out of «Сводная таблица»). The message lists those rows and blocks verbatim and the report path, then both ways out: re-invoke to let the fix loop fix them, or record the decision that rejects a finding in an ADR or in the package's spec and commit it — the next review reads it through the digest and moves the finding to «Что здесь НЕ проблема»; a hypothesis row closes with the note «закрыто решением автора» in «Гипотезы» (ADR-057). Equal → the human already stopped on this report; go to R3.

   Why stop before R3: an implementer «fixing» a security finding on a wrong model of the framework produced a declaration-order fix that two reviews praised while authentication still ran before the scrub. The stop count is bounded by `max_review_attempts`, since each stop is followed by an R3 attempt.

### R3. Fix loop

`/review2` re-reviews the whole range non-deterministically, so fresh Medium/Low findings surface every round; looping on `findings_total` never converges. The first pass fixes everything, later passes chase Critical/High only.

- **Attempt 1** runs if `findings_total > 0`; `findings_block` = the whole «Сводная таблица» plus «Критические проблемы» when present, from the R2 report.
- **Attempts ≥ 2** run only if `findings_ch > 0`; `findings_block` = the C/H rows plus «Критические проблемы» — the bodies carry «Как перепроверить», which a `[semantics]` or `[fix-unconfirmed]` row is fixed through.
- No attempt runs on this report → Phase 4.
- Per iteration:
  - `state.review_attempts += 1`; above `max_review_attempts` → `BLOCKED: REVIEW_NOT_CONVERGING` with the current C/H findings.
  - `state.dispatch_n += 1`, `state.current_step_allowed_paths = ["**/*"]` — a finding can sit in any file of the branch diff — heartbeat `{"event": "review_iteration", "details": {"attempt": N, "findings_total": X, "findings_ch": Y}}`, persist.
  - The quota check of L2 with this iteration's `<tier model>`, then `Agent(subagent_type="implementer", model=<tier model>, prompt=<review-fix prompt>)`, tier `strong` when `findings_block` holds a Critical, else `standard`. Findings `/review2` moved to «Что здесь НЕ проблема» are not in the block; the attempt number is not an escalation trigger. `not found` fallback and agent death as in L3.
  - Agent returned → `state.current_step_allowed_paths = null`, persist. Its dispatch record (L5), committed alone — before the envelope is read, so a failed review-fix still leaves one.
  - Parse the LAST ```` ```json ```` block as the **single-step** envelope of `~/.claude/agents/implementer.md` §Single-step mode envelope:
    - `STAGE_DONE` → requires `sha` and `step_id == "review"`, else `ENVELOPE_VIOLATION`.
    - `BLOCKED` → flat `{category, message, details}`; escalate as `BLOCKED: <category>`, its root `details` becoming `blocker.details`. `NEEDS_DECISION` / `NEEDS_MANUAL_VERIFICATION` → escalate under that status.
    - `test_full_scope`, before any escalation: other than `"full"`, or absent → `state.test_full_scoped = true`; `"full"` on a `STAGE_DONE` → `false`, because that suite ran on every fix the loop has made so far. Persist; F0 acts on it.
  - Re-run R1 + R2 and re-evaluate the loop condition.

## Phase 4 — Finale

### F0. Full suite after a scoped review-fix

`state.test_full_scoped` true → the last review-fix ran a subset, so the final code has not met the whole suite. Run T1 once more, now. Green at once → F1. Its red branch committed a fix → back to R1 after the green rerun: no review has read that commit.

### F1. Session Map sanity check

Ask L1 once more. `next_action` other than `phase3` → `BLOCKED: SESSION_MAP_NOT_FULLY_CLOSED`, which also catches a step no line covers.

### F2. State finalization

`status = "done"`, `completed_at = now()`, `phase = "done"`, `heartbeat = {"event": "done", "at": now(), "details": {}}`, persist.

`<base>` = the first existing ref of `origin/staging`, `staging`, `origin/HEAD`, `origin/main`, `main`, `origin/master`, `master` — the order `/pr-describe` uses. Print:

```
DONE: план завершён.
  ветка: <state.branch>, commit <base>..HEAD: <count>
  время: <span.py <state.started_at> <state.completed_at>> — wall-clock от bootstrap, паузы на BLOCKED включены
  шагов: <число ключей done в ответе L1>/<число non-skipped шагов> (+ пропущено по plan-meta skip: <K>)
  последний commit: <state.last_commit_sha>
<the report at state.last_review_report has a «Для соседнего репо» section:>  для соседнего репо: <N> блоков<, из них [security]: K> — вне fix loop, правка у соседа; отчёт в «Документах»
<state.pre_existing non-empty:>  старые ошибки вне diff: <N> — <file:line and a few words each, on this one line>; не исправлялись, скептик не проверял, заводить ли долг, решаешь ты
<state.verify_skipped non-empty:>  без spec-verify (verifier умер): <step ids>
<some envelope reported a subset:>  test_full: часть запусков шла на подмножестве, полный набор прошёл <перед review | после исправлений по review | перед review и после исправлений>

<Spec Kit package: the gate: lines of gates.sh status run now, one per gate; C1 skipped → its reason instead>

<state.leftover_findings non-empty:>
Review сошлось по Critical/High; остались непочиненные Medium/Low (осознанно не гонялись по кругу):
  №<i>: <state.leftover_findings, one line per finding, numbered — F4 refers to them by number>
```

No paths here: they all go to F4's «Документы» (`~/.claude/rules/response-style.md` §Closing a finished piece of implementation).

### F3. Where the run's time went

Directly under the summary, run and print as-is:

```
python3 ~/.claude/skills/orchestrate-plan/scripts/where_time_went.py
```

It reads this session's transcript: a line per subagent, then the summed subagent time split by what consumed it, all off record timestamps — no agent is asked, since none has a clock between turns. Read two numbers across runs: implementer dispatches against bundles (each extra one is a re-dispatch; the causes are in the observations entries), and the gate share. `test_full` runs once per bundle (`~/.claude/agents/implementer.md` §TDD discipline), so a high share points at the suite itself or at `test_quick` filters grown too wide, not at the cadence.

It never blocks the finale: any failure prints one line and exits 0.

### F4. What the author does next

The last output of the run, shaped by `~/.claude/rules/response-style.md` §Closing a finished piece of implementation; nothing is printed after it. Fill it before printing:

- **checkpoints** — 2–5 scenarios from the package's `spec.md` user stories and their acceptance scenarios (Spec Kit), else from the `Done when` lines of the steps this run closed: the ones tests do not cover. Walk each one yourself before printing, a UI in Playwright, on the stack the repo documents. A defect found there joins the tails. Only a scenario that hit a wall (§Closing lists them) goes to the author;
- **run command** — from the repo's `CLAUDE.md`, `README.md`, `Makefile` or `docker-compose*.yml`, in that order; none states one → the scenarios that need it are printed as not checked, for that reason;
- **tails** — the count of `state.leftover_findings` plus anything gates or this session flagged as drift.

```
Проверил сам:
  - <scenario> → <what was seen | не проверено: причина>

Что сделать тебе:
  <n>. <per scenario behind a wall:> Проверь руками: <scenario> → <expected result>; <where it is seen>; запуск: <run command>. Не смог сам: <the wall>
  <n>. <tails non-empty:> Хвосты: скажи «закрой хвосты» — починю №1–№<N><, и <M> расхождений в документах>
  <n>. MR: скажи «делай MR» — отправлю ветку и открою MR с текстом /pr-describe. Без этого push и MR не делаю.
     <HEAD subject not fix/feat:> Последний commit ветки — `<HEAD subject>`: pipeline MR подписан им, а release решает заголовок MR.

Документы:
  - <state.last_review_report non-null: its absolute path> — отчёт последнего review
  - <absolute plan_path> — план <, задачи пакета>
  - <Spec Kit: absolute package dir>/spec.md — spec пакета
  - <state_dir>/orchestrator.json — state прогона; rm -rf <state_dir> перед повторным запуском этого плана с нуля
```

Stop.

## Multi-run plans

B4 refuses more than 30 non-skipped steps. The answer is the same plan executed in several runs, each ending where the tree is coherent and shippable — a user story delivered, a set of removals finished, never mid-rename. The mechanism is `skip` alone: a run is defined by which steps carry **no** marker.

Every step outside the current run carries `skip: true` naming its run — **the finished runs included**, or a completed run is bundled again and re-implemented on top of itself.

Between runs, in order:

1. put the run that just closed back under `skip` (`# run N — done, see Progress Log`);
2. take the next run's steps off `skip`;
3. delete `## Session Map` entirely — B5 reuses an existing map, and a closed map hides every step just enabled;
4. `rm -rf <state_dir>` — it holds the previous run's totals and its `done` status;
5. re-invoke.

Numbering that is not the dependency order means a hand-written map (B5). The run boundary is also where merging the base branch and B4.7's `analyze` pass are cheapest. Record per run, in the Progress Log, how many bundles needed a second dispatch and why: re-dispatch causes cluster, and that paragraph turns the third occurrence into a line in the plan's `## Notes`.

## BLOCKED escalation (any phase)

1. Update state:
   ```
   state.status = "blocked"
   state.blocker = {
     "category": "<CATEGORY>",
     "message": "<human-readable message>",
     "step_id": "<blocker.step_id, or null>",
     "details": <blocker.details, or {}>,
     "raised_at": now(),
     "raised_by": "<bootstrap|orchestrator|implementer|verifier|converge|review>"
   }
   state.heartbeat = {"event": "blocked", "at": now(), "details": {"category": "<CATEGORY>"}}
   persist(state)
   ```
2. Print (Russian):
   ```
   BLOCKED: <CATEGORY>
   <message>

   step_id: <state.blocker.step_id or "—">
   last_commit_sha: <last_commit_sha or "—">
   state: <state_dir>/orchestrator.json
   <state.blocker.details.stash_ref present: «незакоммиченные правки упавшего шага лежат в stash: <stash_ref> — git stash show -p для диагностики»>
   <state.blocker.details.head_test_full starts with "red": «test_full красный уже на закоммиченных шагах группы — сначала почини их, иначе resume упадёт снова»>

   Что делать: <the category's action from the table below>
   Resume: /orchestrate-plan <plan_path>
   ```
3. STOP. No recovery attempt, no loop.

| Category | Raised in | Что делать |
|---|---|---|
| `DIRTY_WORKTREE` | B1 | Сделай commit или stash, запусти |
| `PLAN_ALREADY_COMPLETE` | B2 | `rm -rf <state_dir>` для повторного запуска того же плана, либо запусти другой план |
| `PLAN_PATH_MISMATCH` | B2 | MD5-коллизия или скопированный вручную каталог state: `rm -rf <state_dir>`, запусти |
| `REPO_MISMATCH` | B2 | План продолжают из другой рабочей копии: вернись в `state.repo_root` либо `rm -rf <state_dir>` |
| `BRANCH_MISMATCH` | B3 | Вернись на ветку из `state.branch` либо `rm -rf <state_dir>` для старта на текущей |
| `STEPS_NOT_PARSEABLE` | B4 | Приведи заголовки к каноническому виду (`references/plan-format.md`), commit, запусти |
| `PLAN_TOO_LARGE` | B4 | Раздели план через `skip` (раздел Multi-run plans), commit, запусти |
| `PLAN_META_INVALID` | B4 | Исправь `tier` на `standard` или `strong`, commit, запусти |
| `BOOTSTRAP_COMMIT_FAILED` | B9 | Устрани причину отказа commit, запусти: B9 повторит его |
| `BASE_MISSING` | B6/L1 | История переписана, начального commit больше нет: `rm -rf <state_dir>`, запусти. Выполненное возьмётся из Progress Log |
| `RUN_STATE_FAILED` | B4/B5/B6/L1 | Причина в сообщении (нечитаемый план или state, отказ git): устрани её, запусти |
| `DRIFT_DETECTED` | B6/L1 | Разбери commit из списка. Свой или слияние базовой ветки прими запуском с `accept-drift`, чужой отмени |
| `AGENT_DIED` | L3/R3 | Subagent умер дважды подряд: проверь harness и лимиты, запусти. Уже сделанные шаги найдутся сами, правки умершего агента — в stash из сообщения |
| `QUOTA` | L2/R3 | Все аккаунты ротации `cswap` исчерпаны: дождись `nearest_reset` из сообщения, запусти. Агент не отправлялся, прогон продолжится с этой отправки |
| `ENVELOPE_VIOLATION` | L4/R3 | Правки агента убери в stash, запусти: commit шагов запишутся по маркерам |
| `PROGRESS_LOG_WRITE_FAILED` | L5 | Устрани причину отказа commit, закоммить или откати файл плана, запусти: L1 допишет недостающее |
| `SPEC_MISMATCH` | L6 | Revert commit шага, запусти: шаг реализуется заново. ЛИБО поправь план, commit, запусти. ЛИБО просто запусти, принимая расхождение: вердикт по этому commit уже записан |
| `LEDGER_RECORD_FAILED` | B9 | Проход analyze оставил незакоммиченную правку в пакете вне файла плана: разбери, откати, запусти. Итог analyze лежит в `state.analyze_pending`, поэтому resume сам запишет строку ledger. Правку закоммитил — запусти с `accept-drift`: строка назовёт commit, который читал analyze, и сразу станет `STALE` |
| `LEDGER_RECORD_FAILED` | C2 | Проход converge оставил незакоммиченную правку в пакете вне файла плана: разбери, откати, запусти. Строка ledger не записана, поэтому converge пройдёт заново. Правку закоммитил — запусти с `accept-drift` |
| `CONVERGENCE_GAP` | C2 | Перенеси задачи в шаги плана, commit, запусти. ЛИБО просто запусти, принимая расхождение: запись в ledger свежая, C1 пропустится. ЛИБО поправь spec, commit, запусти |
| `REVIEW_RENDER_FAILED` | R2 | Причина в сообщении, данные прогона в `.review2-run/` рядом с отчётом: разбери, запусти |
| `SECURITY_FINDING` | R2 | Прочитай security-строки. Исправлять — запусти: цикл исправлений пойдёт на этом отчёте. ЛИБО отклони находку записью в ADR или spec пакета, commit, запусти: пойдёт новый review. Находка уйдёт в «Что здесь НЕ проблема», строка гипотезы закроется заметкой в «Гипотезы» |
| `REVIEW_NOT_CONVERGING` | R3 | Разбери findings, почини руками, прими через `accept-drift`: счётчик попыток обнулится |
| `SESSION_MAP_NOT_FULLY_CLOSED` | F1 | Запусти: L1 вернёт прогон к незакрытой строке |
| `GATE_FAILURE_3X` | implementer/T1/F0 | Почини руками в commit с маркером `[plan: <step_id>]`: шаг закроется. ЛИБО устрани причину и запусти: шаг повторится. Правки упавшего шага — в stash из сообщения |
| `SPEC_CONFLICT` | implementer | Поправь план, commit, запусти |
| `EXTERNAL_DEPENDENCY` | implementer | Выдай ключ или доступ, запусти |
| `SCOPE_VIOLATION` | implementer/hook | Расширь `allowed_paths` в плане, commit, запусти: B4 пересчитает lease |
| `NEEDS_DECISION` | implementer | Запиши решение в план, commit, запусти |
| `NEEDS_MANUAL_VERIFICATION` | implementer | Проверь руками. Прошло — запусти. Не прошло — revert commit шага, запусти |

Commit, меняющий только файл плана, не считается drift. Незакоммиченная правка плана упирается в `DIRTY_WORKTREE`, поэтому правку плана всегда коммить.

## Prompt: implementer bundle

L3 fills this template. It carries data only: the process, the envelope shapes and the forbidden actions are the implementer's contract, `~/.claude/agents/implementer.md`.

```
BUNDLE: {bundle.session_id} — {len(bundle.steps)} steps, ~{bundle.total_kb}K target budget

STEPS (in order):
{for each step in bundle.steps:}
  ─── Step {step.step_id}: {step.step_text} ───
  body excerpt: {first 5 lines of the step body, indented}
  declared allowed_paths: {comma-separated step.allowed_paths}
  gate_commands:
    lint: {step.gate_commands.lint}
    type: {step.gate_commands.type}
    test_quick: {step.gate_commands.test_quick}
    test_full: {step.gate_commands.test_full}

UNION ALLOWED PATHS (the write lease for this dispatch — the plan-wide source root from B4, not this bundle's declared lists; scope_check.sh denies Edit/Write outside it and never sees a Bash write, a formatter or a code generator):
{bulleted list of source_root}

CONTEXT:
  plan file (read-only): {absolute plan_path}
  last commit: {state.last_commit_sha}
  current branch: {state.branch}
  spec trailer: Spec: {NNN}
  base: unverified

CONTRACT: ~/.claude/agents/implementer.md — bundle mode. Return its bundle-mode envelope, including test_full_scope and details.observations.
```

`base: unverified` is written only when `state.base_unverified` is true. `spec trailer:` is written only when `plan_path` has B4.7's shape; any other plan drops the line. `{NNN}` is that package's three-digit number, or `NNN-<slug>` when the number is shared with another package in `specs/` or in `specs/RETIRED.md` — the trailer rule in the G4 comment of `~/.claude/skills/speckit-retire/scripts/gates.sh`, which says why.

## Prompt: implementer review-fix

```
FINDINGS BLOCK (from the /review2 report file):
{findings_block — raw markdown: the «Сводная таблица» table plus the «Критические проблемы» section when present}

CONTEXT:
  plan file (read-only): {absolute plan_path}
  current branch: {state.branch}
  last commit: {state.last_commit_sha}
  spec trailer: Spec: {NNN}

ALLOWED PATHS: **/* — /review2 covered the whole diff of this run; change only what a finding's fix and its regression test need.
GATE COMMANDS: {commands from plan-format.md §Gate-command discovery}

PROCESS:
  1. For each finding, highest criticality first: regression test where applicable, fix, gates.
     A row marked [semantics] or [fix-unconfirmed] claims something about how the framework
     executes the code: its regression test MUST walk the execution path named in that
     finding's «Как перепроверить» line — a test of the edited declaration alone does not count.
  1a. Never write or edit a record of an author's decision (an ADR, a spec or checklist note
      saying the author accepted or waived something): render ignores one written by this
      loop (ADR-057), so it closes nothing and costs an iteration.
  2. test_full before committing.
  3. One commit: `fix(<scope>): <what the fixes change> [plan: review]`, its body naming each
     finding by `file:line` and defect (/commit §Format) — the report lives in gitignored
     scratch, so a message that only points at /review2 tells the next reader nothing.

CONTRACT: ~/.claude/agents/implementer.md — review-fix mode. Return its single-step envelope with step_id "review", including test_full_scope and details.observations.
```

`spec trailer:` follows the bundle prompt's rule.

## State file helpers

State is JSON at `<state_dir>/orchestrator.json`, read with `Read`, written with `Write` (full overwrite). Timestamps are ISO 8601 UTC (`date -u +%Y-%m-%dT%H:%M:%SZ`).

**`persist(state)`** = set `state.updated_at = now()`, then write the file. Every state change goes through it.

`heartbeat` is overwritten on every transition and is not a history; anything the finale needs lives in its own field (`bootstrap_warnings`, `leftover_findings`, `pre_existing`). History is `git log` plus the Progress Log.

**Commits and `last_commit_sha`.** After every orchestrator commit — B9, L1 records, L5 progress, a dispatch record committed alone, C2, a ledger row — set `state.last_commit_sha = $(git rev-parse --short HEAD)` and persist. The field only feeds the bundle prompt and the DONE summary; drift is `run_state.py`'s, which needs the `[plan: orchestrator]` marker on each of these commits and no sha of ours.

Ledger rows (B9 analyze, C2 converge) are recorded after the commit they describe and committed alone: `git add <package>/gates.md`, `chore(orchestrator): record <gate> gate [plan: orchestrator]`. `gates.sh record` stamps HEAD (B9's `--commit <sha>` instead, after a resume moved HEAD), and staleness skips only commits touching nothing but `gates.md` — a row committed together with the plan reads `STALE` the moment it lands. It also refuses (exit 2) while the package holds uncommitted changes besides `gates.md`; both record points follow the plan commit, so a refusal means a dispatch wrote into the package outside the plan file → `BLOCKED: LEDGER_RECORD_FAILED` with its stderr.

Never rewrites history — the orchestrator's bookkeeping commits (`chore(orchestrator)` / `fix(plan)` / `docs(plan)`) stay on the branch as they are; squashing before MR is manual, if at all. So a run ends on a bookkeeping commit, and that is allowed: `~/.claude/rules/private.md` §GitLab merge requests asks for a `fix`/`feat` commit anywhere in the MR, not last. The cost is the MR pipeline's label, never the release; F4 names the head commit.

**Scope lease.** `current_step_allowed_paths` is a lease on one dispatch: set immediately before spawning a subagent (L2, R3), released to `null` the moment it returns (L4, R3). `scope_check.sh` reads it live and judges only writes carrying an `agent_id`, so a standing lease would catch the agents of `/speckit-converge` and `/review2`, which no bundle's scope ever described.

- A bundle's lease is `source_root` (B4), never a step's or a bundle's own list. Under a plan written per `~/.claude/rules/plan-scope.md` the union of `allowed_paths` already is the source root; an enumerating plan is widened to its top-level directories with a bootstrap warning. The rule file holds why, and when narrowing is justified; per-step lists stay in the plan as the declaration spec-verify reads.
- The hook itself — discovery by `session_id` + `status`, the files it keeps subagents off, the deny shape — is documented in the header of `~/.claude/hooks/scope_check.sh`.

## Tests

`~/.claude/skills/orchestrate-plan/tests/README.md` — the smoke fixture, its expected run outcome, and the runnable contract check.
