# Plan format

What `/plan`, `/plan-fix` and `/orchestrate-plan` read from a plan file: step headings, `plan-meta`, weight classes, packing targets, the Session Map line, gate-command discovery. A rule changes here, never in a copy inside a SKILL.md. The Progress Log format lives in `~/.claude/skills/plan/SKILL.md` §Section: `## Progress Log`.

## Step headings

A step is a heading matching one of these patterns (Python `re`, MULTILINE), tried in order, first match wins per line:

| # | Pattern | Example | step_id | step_text |
|---|---------|---------|---------|-----------|
| 1 | `^### Step (\d+(?:\.\d+)*): (.+)$` | `### Step 3.2: Implement FooReader` | `3.2` | `Implement FooReader` |
| 2 | `^### Step (\d+(?:\.\d+)*)\. (.+)$` | `### Step 3.2. Implement FooReader` | `3.2` | `Implement FooReader` |
| 3 | `^### S(\d+(?:\.\d+)*)[\.:] (.+)$` | `### S1. Типы и репозиторий`, `### S1: …` | `1` | `Типы и репозиторий` |
| 4 | `^### (\d+(?:\.\d+)*)[\.:] (.+)$` | `### 1.1. Описание`, `### 1.1: …` | `1.1` | `Описание` |
| 5 | `^## Step (\d+(?:\.\d+)*): (.+)$` | `## Step 1: Title` | `1` | `Title` |
| 6 | `^## S(\d+(?:\.\d+)*)[\.:] (.+)$` | `## S1. Title`, `## S1: Title` | `1` | `Title` |

- A heading without a numeric prefix (`### Steps`, `### Open Risks`) is never a step, which is what lets non-step sections sit between steps.
- A Session Map or Progress Log may write a pattern-3/6 id with its `S` (`S1`); readers strip a leading `S` before comparing with `step_id`.
- **Step body** = the lines from the heading to the next heading of any level. Weight, the tier heuristic, the `plan-meta` lookup and checkbox ticking all use this boundary.
- Numbering gaps and duplicates are not validated; steps run in document order.
- Rewriting a non-canonical heading: target `### Step N.M: <Title>` (pattern 1) unless the plan already uses another canonical style — then keep that style. A canonical heading is never converted to another canonical style.
- `/orchestrate-plan` B4.5 normalizes two fuzzy forms before parsing (a step word plus a number; a bare number with a dash or paren, under a safety precondition). Anything else that reads like a step — prose, bullets, an unnumbered heading — is invisible to every parser.

## `plan-meta`

An HTML comment in the step body whose content starts with `plan-meta:`, followed by YAML. All keys optional.

```html
<!-- plan-meta:
allowed_paths:
  - "app/**"
  - "tests/**"
gate_commands:
  lint: "make lint"
  type: "make analyse"
  test_quick: "<the step's tests plus the tests of what calls the code it changes>"
  test_full: "make test"
skip: false
tier: strong
-->
```

- `allowed_paths` — globs declaring what the step writes: the repo's **source root** plus the doc trees a closeout step writes, never an enumeration of the subtrees one step expects to touch (`~/.claude/rules/plan-scope.md`). A docs-only step keeps its narrow doc globs. Missing → `["**/*"]`, with a bootstrap warning. No hook reads this key: `scope_check.sh` judges writes against the orchestrator's plan-wide lease — the union of these lists, widened to top-level directories when they enumerate (`/orchestrate-plan` B4 `source_root`); the spec-verify pass reads the key as the step's declared intent.
- `gate_commands` — `lint`, `type`, `test_quick`, `test_full`, each optional. A missing field is `null` and is filled by discovery (below). Never an invented command.
- `test_quick` is the only test gate an intermediate step of a bundle passes — `test_full` runs once per bundle (`~/.claude/agents/implementer.md` §TDD discipline). So it covers the step's own tests **and** the tests of whatever calls the code the step changes, because the caller is where a rename or a reshaped return breaks. The stack's related-tests selection where it has one, otherwise a filter naming those test files; a filter over the step's own test file alone lets the regression ride to the bundle's end.
- `skip: true` — deferred: counted in `steps_total`, never dispatched, **never placed in a Session Map bundle**, never ticked. Say why in a YAML comment, e.g. `skip: true  # run 2`.
- `tier` — `standard` | `strong`, the model the step's bundle runs on. Missing → the keyword heuristic in `~/.claude/docs/subagent-routing.md` §Tier heuristic. Any other value blocks the run at bootstrap (`PLAN_META_INVALID`). Ignored on a skipped step.

Lines inside a `plan-meta` block or a fenced code block are never rewritten by any of the three skills, so the block is safe to author by hand.

## Weight classes

Classified from the step body, Heavy's conditions checked first, then Medium's, else Light. A skipped step weighs 0.

| Class | Weight | Heuristic |
|---|---|---|
| Heavy | 120K | body > 120 lines, or names > 3 files, or says "refactor" / "migration" / "audit" / "investigate" / "sweep" |
| Medium | 70K | body 30–120 lines, or has code blocks, or names ≤ 3 files |
| Light | 30K | body ≤ 30 lines, no code blocks, no "implement" / "refactor" |

## Packing targets

Both executors pack with one greedy loop and different targets, because the steps run in different windows:

- **Session target — `/plan next`: 320K.** The steps run in the main session.
- **Bundle target — `/orchestrate-plan` B5: ≈60 % of the implementer subagent's window** — 600K on a 1M model, 120K on 200K. It is a fraction, not a constant: a number copied forward after the window grew is how bundles end up a third of the size they could be. Every dispatch re-reads the plan, the contracts and the shared sources (~180K), and a smaller bundle pays that again.

```python
sessions, cur = [], []
for step in non_skipped_steps:                      # document order
    if cur and sum(s.weight for s in cur) + step.weight > TARGET:
        sessions.append(cur)
        cur = []
    cur.append(step)
if cur:
    sessions.append(cur)
```

No single step outweighs either target, so every session holds at least one step and none is oversized by construction.

## Session Map

At the end of the plan, before `## Progress Log`:

```markdown
## Session Map
<!-- packed-for: bundle 600K -->

- [x] S1 (~540K) Steps 1.1, 1.2, 1.3, 2.1 — done 2026-05-09 14:05–15:40 (1h35m)
- [ ] S2 (~490K) Steps 2.2, 2.3 — **current**
- [ ] S3 (~210K) Steps 3.1, 3.2
```

- Line: `- [<x or space>] S<N> (~<sum>K) Steps <ids> — <status>`. The first `[ ]` line is the current session; `**current**` is a cue for humans and no logic reads it. Status: `done <YYYY-MM-DD>`, `**current**`, or empty. `/orchestrate-plan` writes the bundle's wall-clock span instead of the bare date — `done 2026-05-09 14:05–15:40 (1h35m)`, local time, the end dated only when it falls on another day (`scripts/span.py`); `/plan commit` keeps the date, having no start time. No reader parses the status, so both forms are valid.
- `<ids>` — generators write a comma list of step ids as the headings write them. Readers also accept an inclusive range `A-B` (hand-written maps), meaning every non-skipped step from A to B in document order.
- Skipped steps are in no session and add nothing to `<sum>`.
- `<!-- packed-for: <session|bundle> <TARGET>K -->` — written by whichever generator packed the map, so one executor never silently runs a map packed for the other's window. No marker → both executors take the map as-is, whether it was written by hand or generated before the marker existed; to have such a map repacked, add the marker naming the window it was packed for, or delete the map.

## Gate-command discovery

One order for every skill that has to find a project's lint, type and test commands — `/orchestrate-plan` filling a `null` `gate_commands` field at bootstrap, `/plan` and `/plan-fix` writing them, `/review-fix` verifying its fixes:

1. The project's `CLAUDE.md` — where a repo documents an execution wrapper («run inside the app container»), a required runner or flag and its known baseline failures. A wrapper it names applies to every command found below, so a containerized suite never runs host-side.
2. Makefile targets — the declared entry point regardless of language.
3. The language manifest — `pyproject.toml`, `composer.json`, `package.json`, `Cargo.toml`, `go.mod`.
4. The CI config.
5. The stack's defaults.
