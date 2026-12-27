---
name: speckit-gates
description: "Which Spec Kit gates have actually run against a specs/NNN-* package and how stale each is at HEAD; records the analyze and converge runs, which leave no trace in the package. Use when the user runs `/speckit-gates [PKG]` or `/speckit-gates record <gate> <outcome>`, asks what step of the spec pipeline is missing or what to run next, and whenever /plan, /plan-fix or /orchestrate-plan needs the gate state of a package."
allowed-tools: Bash, Read, Grep, Glob
---

# Speckit-Gates Skill

**Arguments:** `"$ARGUMENTS"` — empty, a package path, or `record <gate> <outcome>`.

The pipeline is set in `~/.claude/rules/spec-kit.md` §Spec Kit command set; the gates this skill reports are
`specify → revision → clarify → plan → checklist → tasks → analyze → implement`, followed by two informational
lines: `converge` (it fires on its own conditions) and `retire`. This skill
answers one question mechanically: **which of those actually ran against the package in front of
you, and is that answer still true at HEAD.** It does not run any of them.

## Dispatch

| Invocation | What happens |
|---|---|
| `/speckit-gates` | Status of the package the branch is working on |
| `/speckit-gates specs/NNN-<slug>` | Status of that package |
| `/speckit-gates record <gate> <outcome>` | Append a ledger row for `analyze` or `converge` |

All three go through `scripts/gates.sh` — the skill never re-implements its checks in prose:

```
~/.claude/skills/speckit-gates/scripts/gates.sh status [--package specs/NNN-<slug>] [--base REF]
~/.claude/skills/speckit-gates/scripts/gates.sh record <gate> <outcome> [--package DIR] [--note TEXT]
```

Run it from inside the repo (any worktree). It needs git, not `.specify/` — so it works in a
worktree where Spec Kit itself is not initialised. The base (used only to find the package from the
branch diff) defaults to the first existing of `origin/staging`, `staging`, origin/HEAD's branch,
`origin/main`, `main`, `origin/master`, `master`; `--base` overrides and fails if it does not resolve.

## Reading the output

One line per gate, `gate:<name> status:<STATE> <detail>`, plus the first unclosed gate and the
command that closes it. Exit code: `0` every scored gate fresh, `1` something missing or stale,
`2` usage or lookup error; `INFO` lines never count. Callers (`/plan`, `/orchestrate-plan`) read
and quote the `gate:` lines verbatim, not the exit code — do not paraphrase them into a prose
verdict.

| STATE | Meaning |
|---|---|
| `OK` | Trace present, and for ledger gates recorded at HEAD |
| `MISSING` | No trace at all |
| `OPEN` | Started but not closed — unchecked checklist items, unclosed Session Map sessions, open tasks under `Phase N: Convergence` after the Session Map closed, some but not all task boxes ticked, a `Phase N: Convergence` in `tasks.md` with no ledger row |
| `STALE` | Ledger row exists but the branch moved past it — the detail says by how many commits |
| `UNKNOWN` | Cannot be judged: `tasks.md` has neither a Session Map nor task checkboxes, no Session Map and not one box ticked, or a recorded sha absent from this copy |
| `INFO` | Informational gate; the underlying state is in brackets in the detail. `converge` is `INFO` unless `implement` is `OPEN` (an interrupted `/speckit-implement` is what converge resumes; an orchestrated run resumes by re-invoking `/orchestrate-plan`); `retire` is always `INFO`; `revision` is `INFO` on a package created on or before `REVISION_SINCE` (`scripts/gates.sh`), which predates the revision step |

## Where each signal comes from

Derived from the package, never from a checkbox someone had to remember to tick:

- `specify` — `spec.md` exists.
- `revision` — a `- Revision YYYY-MM-DD` line inside `## Clarifications`, written by the revision
  step of `/speckit-specify`; `MISSING` closes with `/speckit-revision NNN`, which writes that line
  into the named package. No `**Created**`, or `**Created**` not later than `REVISION_SINCE`, reads
  `INFO`: the package is older than the step.
- `clarify` — a `- Q:` line or a `- Skipped YYYY-MM-DD:` line inside `## Clarifications` (the two
  forms `/speckit-clarify` writes). The heading alone does not close it: the revision line creates
  the section before any question has been asked.
- `plan` — `plan.md` exists.
- `checklist` — `checklists/*.md` exist; open `- [ ]` items make it `OPEN`.
- `tasks` — `tasks.md` exists.
- `implement` — both sanctioned executors leave a trace, and they are read in this order:
  - `## Session Map` in `tasks.md` (an `/orchestrate-plan` or `/plan` run) — every session `[x]` is
    done. Task checkboxes are not read then, although both executors now tick them: a skipped or
    `PARTIAL` step keeps its boxes open by design, and packages from before the ticking sit far
    below 100% with the feature merged (008 at 22 of 166). A gate built on them would report
    finished packages as unfinished. The one exception: open tasks under `## Phase N:
    Convergence` make it `OPEN` — converge appends them after the map is closed, so the map cannot
    see them, and this is what makes `converge` scored.
  - otherwise the task checkboxes that `/speckit-implement` ticks — all ticked is `OK`, some is
    `OPEN` (interrupted), none is `UNKNOWN`: zero ticks cannot tell "not started" from "built
    without ticking".
- `analyze`, `converge` — the ledger, because neither leaves a trace: analyze is read-only, and
  converge writes nothing at all when the code already satisfies the artifacts. A `Phase N:
  Convergence` header in `tasks.md` proves a converge that *found gaps*; it cannot prove the
  clean run, which is the one the author most wants credit for. A ledger row stays fresh across
  a commit that touches nothing but `gates.md`; committed together with any other file, it reads
  `STALE` the moment it lands.
- `retire` — the package's last event in `specs/RETIRED.md` (see `/speckit-retire`).

## The ledger

`specs/NNN-<slug>/gates.md`, tracked by git, one row per run:

```
| gate     | commit  | date       | outcome           | note |
| analyze  | 9f3ac21 | 2026-08-20 | clean             |      |
| converge | 27734e9 | 2026-08-23 | 3 tasks appended  |      |
```

Rows are appended, never edited: freshness is `commit..HEAD`, so an old row is not wrong — it is
evidence with a date on it. Editing a sha by hand is how the ledger starts lying. A `|` in an
outcome or note is written as `\|`.

`record` accepts only `analyze` and `converge`. Anything else is refused with the reason — the
other gates are derived, and a hand-written row for them would compete with the file that
already proves it.

## After running analyze or converge

Record the outcome in the same turn. The author commits the checked artifacts and the row through
`/commit`; only `/orchestrate-plan` commits both itself, inside its own run (its «Commits and
`last_commit_sha`»).

1. Record:
   ```
   /speckit-gates record analyze clean
   /speckit-gates record converge "3 tasks appended"
   ```
2. `record` refused with `в <pkg> есть незакоммиченные правки` (exit 2) → the package holds changes
   besides `gates.md`, and a row stamped at HEAD would name a sha that is not the state checked
   (converge's appended tasks always land here). List the files it printed and stop:
   «закоммить их через `/commit`, затем запусти `/speckit-gates record <gate> <outcome>`».
   Nothing is recorded.
3. Recorded → offer `/commit` for `gates.md` alone; when `gates.md` is the tree's only change, say
   that instead. Committed together with any other file, the row reads `STALE` the moment it lands.

Invoked from an `after_analyze` / `after_converge` hook of the repo's `.specify/extensions.yml`,
the run being recorded is the one that just finished: take the same three steps with its outcome,
then print the status. Do not ask the user what the outcome was — you just watched it. The calling
command's own record step then sees this run handled and skips.

## What this skill does NOT do

- Does not run `/speckit-*` commands. It reports; the user (or `/orchestrate-plan`) runs them.
- Does not write to `spec.md`, `plan.md` or `tasks.md`. The only file it writes is `gates.md`.
- Does not commit. It offers `/commit` for `gates.md` alone (step 3 above).
- Does not judge whether the code is correct — that is `/review2`. Its question is narrower:
  whether what was agreed was checked against what was built.

## Output

Print the script's own output as-is, then at most two lines of Russian: what the first unclosed
gate means for the work in flight, and the command to close it. No restating the table in prose.
