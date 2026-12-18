---
name: plan
description: Plan document operations. Use when the user runs `/plan PATH` (review the plan, always including its readiness for `/orchestrate-plan`), `/plan PATH next` (start and run the next context-budgeted session) or `/plan PATH commit` (close the session into the plan's Progress Log). Applying the review to the plan is /plan-fix.
---

# Plan Skill

Argument: path to a markdown plan file, optionally followed by a mode keyword (`next` or `commit`).

## Dispatch

| Invocation | Mode | Purpose |
|---|---|---|
| `/plan PATH` | review | Critical review of the plan document (default); always reports `/orchestrate-plan` readiness |
| `/plan PATH next` | next | Start a new context-budgeted session of plan execution |
| `/plan PATH commit` | commit | Close the current session, log progress, generate the next-session prompt |

A mode keyword other than `next` or `commit` is treated as `review`.

**Path resolution (all modes):**
- Accept absolute, relative, `~`-prefixed paths and bare filenames. Resolve to a canonical absolute path before any read or write: expand `~`, resolve against CWD, normalize `./`, `../` and symlinks.
- **Bare-filename fallback:** a PATH with no `/` that does not exist gets one more try at `<CWD>/docs/<filename>`. A PATH containing `/` must exist exactly where written.
- Still missing → stop and ask the user. Never scan the filesystem for similar names.
- Use the absolute path for every operation, including inside Next prompt blockquotes, so the prompt survives `/clear` and any CWD.

**Plan format** — step headings, `plan-meta`, weight classes, the session target, the Session Map line, gate-command discovery: `~/.claude/skills/orchestrate-plan/references/plan-format.md`.

**Language:** all user-facing text is Russian; identifiers, file paths, framework names and technical terms keep their original form. Structural markers inside the plan file (`## Session Map`, `## Progress Log`, field labels, step labels) stay English.

**Writes:** review mode writes nothing. `next` and `commit` write only `## Session Map`, `## Progress Log`, and commit's checkbox ticks; the plan body is the contract and is otherwise never touched. Past Progress Log entries are never edited. A malformed Session Map or Progress Log → stop and ask the user, never auto-repair.

---

# Mode: review

Argument: `/plan PATH` (no mode keyword).

## What to do

1. Resolve PATH and read the plan.
2. Read the code and configs the plan references (paths, modules, services, migrations). Every architectural claim is checked against the real code, never reviewed in a vacuum.
3. **Clarification phase** (below) — after reading, before the verdict.
4. Produce the review over the dimensions below; skip a dimension with nothing to say.
5. **Orchestration readiness (dimension 9) is never skipped.** When steps are not canonical or lack `plan-meta`, lead that section with a paste-ready rewrite; show it, never apply it.
6. Do not start implementing the plan.

## Clarification phase

Resolves blocking ambiguity in the plan or its assumptions before the verdict. Not consulting, not implementation guidance.

### When to ask

ONLY if at least one candidate "Критическое замечание" changes its **existence** or **fix wording** depending on the answer of the product owner or plan author. If every Critical and Important finding is stable across all answers — skip the phase silently.

### What NOT to ask

- Anything that follows from the plan, `CLAUDE.md`, the feature package (`specs/NNN-*/`) or `docs/adr/` — re-read carefully.
- Implementation choices (which library, what method name) — the model's job.
- Taste and style.
- Questions whose answer only affects "Рекомендации".
- Hidden assumptions — record them as findings; ask only when a finding actually flips on the answer.

### How to ask

Tool: `AskUserQuestion`.

- **At most 4 questions** per run, ranked by impact on Critical findings; the rest stay findings.
- **2–4 options**, meaningful and mutually exclusive. Forbidden: "use your judgement", "don't know", "you decide".
- The question names the dependent finding: "<fork>. The answer determines the finding for <plan section/line>."
- `header` ≤ 12 chars; `multiSelect: false` by default.

### How to use the answers

- Answers feed the verdict; the report has no separate answers section.
- A finding that depended on an answer ends with `[уточнено]`.
- An answer that eliminates a finding → do not mention it.
- An answer that surfaces a new problem → add it to the right section.

### If the user cancels

Proceed without the answer: drop dependent findings one severity level (Критическое → Важное, Важное → Рекомендация) and mark them «требует подтверждения автора плана».

## Review dimensions

Each finding cites the plan section or line, states the issue concretely, and proposes a concrete fix.

1. **Logic** — steps contradicting each other or earlier decisions; order of operations (step N needs what step N+2 produces); impossible conditions; missing rollback.
2. **Hidden assumptions** — unstated premises about system, data, users or environment, especially ones the actual code contradicts.
3. **Architecture** — layer violations, coupling, patterns that fight the framework, performance traps, data-model defects.
4. **Edge cases and failure modes** — error handling, concurrency, partial failure, retries, rollback, stale cache, empty or huge input.
5. **Security and data integrity** — authZ/authN, validation, injection, PII in logs, migration safety on large tables.
6. **Testability and observability** — how each step is tested in isolation and how production tells us it works.
7. **Scope and sequencing** — steps to split or merge, parallelizable work, risky changes needing a flag or separate PR, reversibility.
8. **Missing entirely** — migrations, deprecations, doc updates, rollout, monitoring, cross-team dependencies, definition of done.

### 9. Orchestration readiness (`/orchestrate-plan`) — ALWAYS evaluate

A mechanical compatibility check, not a taste call: after the review the user must be able to hand the plan to `/orchestrate-plan` without `STEPS_NOT_PARSEABLE` or a run without gate metadata. Check against plan-format.md:

- **9a. Step headings** match a canonical pattern (§Step headings, which also names the only fuzzy forms `/orchestrate-plan` B4.5 normalizes — do not count on it for anything else). Recommend the rewrite as before→after per heading. Flag numbering gaps or duplicates only if they would confuse a human; the orchestrator does not validate gaps.
- **9b. `plan-meta`** per step (§`plan-meta`):
  - `allowed_paths` names the source root (plus doc trees for a closeout step) per `~/.claude/rules/plan-scope.md`. An enumeration of the subtrees one step touches is a finding: every file it fails to name — usually a caller of something renamed — walls the run with a re-dispatch. The lease itself is plan-wide (`/orchestrate-plan` B4 `source_root`): an enumerating plan is widened to its top-level directories, and one step missing the key widens it to `**/*`.
  - `gate_commands` with the project's real commands, at least `test_quick` and `test_full`, derived per §Gate-command discovery from what you read in step 2. Missing → the orchestrator's discovery guesses, and on non-standard toolchains it guesses wrong. A `test_quick` that misses the tests of the changed code's callers is a finding (plan-format.md §`plan-meta`): it is the only test gate between a bundle's intermediate commits.
  - `skip: true` for steps outside this run that stay visible in the body.
  - `tier` — name every step where the keyword heuristic in `~/.claude/docs/subagent-routing.md` §Tier heuristic matches while the step says `tier: standard`: the author may be right, but nothing else surfaces that disagreement.

Emit: canonical headings and sensible `plan-meta` everywhere → one line, «План готов к `/orchestrate-plan`: шаги в каноническом формате, `plan-meta` заполнен.» Otherwise a paste-ready rewrite with this project's real paths and commands.

### 10. Package gates (Spec Kit packages only)

Fires when PATH matches `specs/NNN-<slug>/tasks.md` or the plan's directory holds a `spec.md`; otherwise skip the dimension and its section.

```
~/.claude/skills/speckit-gates/scripts/gates.sh status --package <package dir>
```

Quote the `gate:` lines verbatim; never re-derive them or soften a `MISSING` into prose. Add one line per non-OK gate on what it means for THIS plan:

- `clarify` MISSING → name the step that carries the unresolved ambiguity, if you can.
- `checklist` OPEN → its items belong before implementation.
- `analyze` MISSING or STALE → nobody checked spec ↔ plan ↔ tasks on this version; this review checks executability, not that.
- `converge` — its `status:INFO` line reads `[MISSING]` or `[STALE]` with a closed Session Map → the build was never checked against the spec on this version; this is the gate that catches a dropped user story. INFO never affects the exit code, so the line is the whole signal.

Review mode reports; it never runs a gate.

## Output format

```
# Ревью плана: <имя файла>

## Вердикт
<одна строка: готов к реализации / требует доработки / нужна принципиальная переработка — и почему>

## Критические замечания (исправить до старта)
- [секция/строка] <проблема> → <как исправить>

## Важные замечания (стоит учесть)
- [секция/строка] <проблема> → <как исправить>

## Рекомендации (по желанию)
- [секция/строка] <проблема> → <как исправить>

## Чего не хватает
- <пункт>

## Готовность к /orchestrate-plan (обязательная секция)
<Если план уже готов — одна строка: «Готов: шаги в каноническом формате, plan-meta заполнен.» Иначе — конкретные правки ниже.>

### Заголовки шагов (формат)
- `<текущий заголовок>` → `### Step <N.M>: <Title>`
- ...

### plan-meta по шагам
```html
<!-- plan-meta:
allowed_paths:
  - "<source root glob>"
gate_commands:
  test_quick: "<cmd>"
  test_full: "<cmd>"
-->
```
<по одному блоку на шаг, который требует разметки, с реальными путями и командами проекта>

### tier
- <шаг> — эвристика видит `strong` (<слово>), а plan-meta говорит `tier: standard`
<подсекция только при таких расхождениях>

## Gate пакета (только для specs/NNN-*/tasks.md)
<вывод gates.sh как есть, строками `gate:… status:…`>
<под ним — по строке на каждый не-OK gate: что это значит для этого плана>

## Сильные стороны (кратко — что уже сделано хорошо, чтобы не потерять при правках)
- <пункт>
```

The «Готовность к /orchestrate-plan» section is always emitted: one confirming line when ready, otherwise the first actionable thing the user sees.

## Style

- Direct and concrete: never «возможно, стоит рассмотреть» — write «это сломается из-за X, сделай Y».
- Every finding cites a plan section or line; «противоречит реализации» requires `file.ext:123`.
- Do not retell the plan. If it is good, say so and stop; never invent findings.
- A finding that is taste rather than a defect is marked «trade-off, не баг».

---

# Shared format: Session Map and Progress Log

Both `next` and `commit` read and write two sections at the end of the plan file.

## Section: `## Session Map`

Format and reading rules: plan-format.md §Session Map. `next` creates it on the first pass; `commit` closes one line per session.

## Section: `## Progress Log`

At the very bottom of the plan file; append-only.

**Session entry format (exact):**

```markdown
## Progress Log

### S1 — 2026-05-09
**Completed steps:** 1, 2, 3, 4, 5
**Commits:** abc1234, def5678
**Tech debt / open questions:**
- TODO в `src/x.ts:42` — решить, нужен ли retry
- Решение по `cacheKey` отложено до S3 (нужен ответ product owner)
**Files touched, not reviewed:**
- `src/y.ts` (только diff просмотрен)
**Deviations from plan:**
- Step 3 переписан под другой API — см. commit def5678
**Next prompt:**
> Продолжаем работу по `<absolute PATH>`. Сессия S2 (Steps 6, 7, 8, 9).
>
> Перенесённые из S1 задачи:
> - <tech debt item, если переходит>
>
> Шаги S2:
> 1. Step 6: <one-line description>
> 2. Step 7: <one-line description>
> ...
>
> Огласи этот список шагов в первом ответе, потом приступай к Step 6.
```

**Rules:**

- A **session entry** is an H3 carrying `**Completed steps:**`. `/orchestrate-plan` writes one per step (`### S1.step-1.2 — <date>`) and also appends observations and dispatch-record H3s; those carry no `**Completed steps:**` and every reader here ignores them. Its commits of those records carry `[plan: orchestrator]` and land after the entry's last hash. "The latest session entry" always means the last H3 with that field, never simply the last H3.
- Entries are chronological, oldest first. `**Commits:**` lists short hashes oldest first, so its last hash is the newest commit the entry covers.
- Field labels are English; content is Russian, code and paths in original form. Empty fields are omitted (never `**Commits:** —`, except when git was unavailable).
- `**Next prompt:**` is the blockquote the user pastes after `/clear`: self-contained — PATH, session number, step ids, carried-over items, step list, the instruction to announce the list and start on the first step.

---

# Mode: next

Argument: `/plan PATH next`.

Start the next context-budgeted session and **immediately execute it** in this session — the user invokes `next` from a fresh session and expects work to start, so the start is never handed back: no starter prompt to paste elsewhere, no `/clear` in place of executing. (Commit's `/clear` hint at the session close is not this.)

**Execution model:** after loading context, print a one-paragraph summary (session, step ids, carry-over from the Progress Log if any) and **the numbered list of this session's steps** as the announced sequence of CLAUDE.md §Progress visibility, then execute from the first step.

**Auto-close — the skill's job, not the user's.** Invoke `/plan <PATH> commit` via the `Skill` tool (`skill=plan`, `args=<absolute PATH> commit`) when either holds:

1. **The last step of the announced list is done** and its verification (the step's gate — `make test`, lint, whatever it names) has run with the output seen. Invoke in the same turn, with no summary before it: commit's output is the session close. A step silently dropped from the list makes an unfinished session, not a shorter one.
2. **A blocker unresolvable this turn** — invoke commit BEFORE the stop message; its tech debt and Next prompt carry the rest forward.

**A handoff request, or the author about to `/clear`, is not an auto-close.** Print the handoff block of CLAUDE.md §Context budget discipline and do not invoke commit: commit sweeps a dirty tree into `/commit`, and a handoff request is not a request for that. The block names `/plan <PATH> commit` as the way to log the session into the plan.

Never end a `next` turn with a reminder to type commit. Skip the auto-close only when the user interrupted, asked to halt without closing, or said «не закрывай сессию».

## Case A: first pass — no `## Session Map`

Non-interactive: no `AskUserQuestion`. A user who disagrees with the split edits the map and re-runs `next` (Case B).

1. Parse steps and `plan-meta` per plan-format.md. Skipped steps go into no session. 0 steps → stop with «Не удалось найти шаги в плане. Ожидается канонический заголовок шага, например `### Step N.M: …` (полный список — `~/.claude/skills/orchestrate-plan/references/plan-format.md`). Поправь заголовки и вызови `/plan next` снова.» — no map written.
2. Weigh each non-skipped step (§Weight classes) and pack with the greedy loop at the **session target** (§Packing targets).
3. Append `## Session Map` to the end of the plan via `Edit`, with `<!-- packed-for: session 320K -->` under the heading, the first line marked `**current**`.
4. Optionally print one line: `Session Map записан: <N> сессий по ~<avg>K, S1 покрывает Steps <ids>. Стартую S1.`
5. Announce the S1 step list and start Step 1. Nothing else is written to the plan.

## Case B: subsequent pass — `## Session Map` exists

1. Read the plan; locate `## Session Map` and `## Progress Log`.
   - Marker `packed-for: bundle …` → the map was packed for the orchestrator's window, too wide for one main session. Repack only the `[ ]` lines at the session target (plan-format.md §Packing targets), rewrite them under `<!-- packed-for: session 320K -->`, keep `[x]` lines as they are, and say so in one line. Steps listed in any `**Completed steps:**` of the Progress Log are left out of the repack — a `PARTIAL` orchestrator bundle keeps its line `[ ]` with committed steps on it. No marker → use as-is (plan-format.md §Session Map).
2. The current session is the first `[ ]` line.
3. All `[x]` → «все сессии плана закрыты. Если нужно добавить новые шаги, отредактируй план и Session Map вручную, затем вызови `next` снова.» Stop.
4. **Drift detection.** Take the last hash of `**Commits:**` in the latest session entry and run `git log --oneline -F --invert-grep --grep='[plan: orchestrator]' --grep='[plan: session]' <hash>..HEAD` — bookkeeping commits of the plan file (the orchestrator's, and commit step 8's) follow the entry's last hash and are not drift. No Progress Log, or no parsable `**Commits:**` → warn and skip.
   - 0 commits → no drift.
   - More → the previous session probably closed without `commit`. Show:
     ```
     Дрейф: с момента последнего commit в Progress Log появилось N новых:
       - abc1234 <subject>
       - def5678 <subject>
       ...
     Похоже, предыдущая сессия (S<X>) закрылась без `/plan PATH commit`.

     Варианты:
     (a) Записать ретроспективный Progress Log для S<X> (только commit из git,
         без tech debt из разговора — он утерян) и перейти к S<X+1>.
     (b) Игнорировать дрейф и продолжить с S<X> (если эти commit не относятся
         к плану — например, делал что-то параллельно).
     (c) Стоп — разберусь вручную.
     ```
   - **(a)** → append a session entry for the current `[ ]` session: `**Completed steps:**` = its step ids from the map (best guess), `**Commits:**` = the `git log --reverse` list, `**Reconstructed:** true`, `**Next prompt:**` per the Progress Log format. Close the map line as commit step 7 does, then continue with step 5.
   - **(b)** → no plan change; continue.
   - **(c)** → stop.
5. The latest session entry has a `**Next prompt:**` → treat its contents as this session's instructions, without echoing the blockquote. Print: «Сессия S<N> (Steps <ids>). <one-line carry-over from its «Перенесённые из …» items, if any>. Шаги сессии: <numbered list>. Приступаю к шагу 1.» Then execute.
6. No Progress Log, or a latest session entry without `**Next prompt:**` (`/orchestrate-plan` entries never have one) → note it in the summary if the entry was written by `commit`, synthesize the steps from the map line, and proceed as in step 5.

## Edge cases (next mode)

- **Plan body changed since the map was written** (non-skipped step count differs from the ids in the map) → warn «структура плана изменилась с момента создания Session Map. Проверь актуальность разбиения вручную.» Do not rebuild.
- **The file has `## Session Map` but is not a plan** → ask the user.

---

# Mode: commit

Argument: `/plan PATH commit`.

Close the current session: write a Progress Log entry, close the map line, embed the next-session prompt.

## Steps

1. **Validate:** `## Session Map` must exist («нет Session Map, сначала вызови `/plan <PATH> next`») and hold a `[ ]` line («все сессии уже закрыты»). Current session = first `[ ]` line.

2. **Commit a dirty tree:** `git status --short` non-empty → print
   ```
   Перед закрытием сессии запускаю `/commit` (есть несохранённые изменения):
   <git status --short output>
   ```
   and invoke the `commit` skill without asking — `/plan PATH commit`, or `next`'s auto-close, is that request (CLAUDE.md §Context budget discipline). Afterwards re-run `git status --short`; anything left (a blocking pre-commit hook, files `/commit` deliberately skipped) goes to `**Files touched, not reviewed:**` — no retry loop. `/commit` reporting nothing to commit is a harmless race.

3. **Reconstruct the session from the conversation:** completed steps (the announced list against what was actually reported and changed — an unreported step is not done), partial or deferred steps, unresolved tech debt and questions, files touched but not reviewed, deviations from the plan.

4. **Reconstruct commits:** from the last hash of the latest session entry's `**Commits:**` (none → the HEAD at the time the map was written; ask the user if unclear), run `git log --reverse --oneline -F --invert-grep --grep='[plan: orchestrator]' --grep='[plan: session]' <hash>..HEAD`. The list includes commits made in step 2, leaves out plan bookkeeping, and is already oldest first.

5. **Partial steps:** ask «Step N сделан частично. Отметить как закрытый или перенести в S<N+1>?». Moved → move its id from the current map line to the next one.

6. **Build the session entry** per the Progress Log format. `**Next prompt:**` only when a pending session remains; otherwise end the entry with `**Plan complete:** all sessions closed`.

7. **Write the plan file:**
   - Append the entry under `## Progress Log` (create the section on the first commit).
   - Close the map line: `[ ]` → `[x]`, `**current**` → `done <YYYY-MM-DD>`, `**current**` onto the next pending line.
   - Tick the task checkboxes of every step in `**Completed steps:**` per `~/.claude/skills/orchestrate-plan/SKILL.md` phase L5, step 2 — the rules have one home there because both executors write the same file. A step carried into the next session is not in the list, so its boxes stay open.

8. **Commit the plan file**, so the tree is clean for the next session and for `/orchestrate-plan` B1: `git add <PATH>` alone, `git commit -m "docs(plan): close session S<N> [plan: session]"` — the marker keeps it out of drift detection and out of the next entry's `**Commits:**`, as `[plan: orchestrator]` does for the orchestrator's records. Plan file still dirty after step 2 → it carries edits this commit would sweep in: skip the commit and name the file in the summary. A failing hook → no retry, name it in the summary.

9. **Chat summary (Russian):**
   - What went into the Progress Log, briefly.
   - **Gate пакета** — only when the plan is `specs/NNN-<slug>/tasks.md` AND this commit closed the last pending session: run `~/.claude/skills/speckit-gates/scripts/gates.sh status --package <package dir>` and print the `gate:` lines. This is where «готово» is claimed and the last place to say that the `converge` INFO line still reads `[MISSING]` before review; mid-plan the answer is always «не всё прогнано» and the line is noise.
   - A pending session remains → «можешь делать `/clear`, потом `/plan <PATH> next` в новой сессии». The prompt is already in the Progress Log.
   - Plan complete → say so in one line. Uncommitted leftovers from step 2 → name them and suggest sorting them out by hand.

## Edge cases (commit mode)

- **No commits and no notable progress:** ask «в этой сессии нет ни одного commit и заметного прогресса. Точно закрывать сессию? (y/n)». `n` → change nothing.
- **Session went over budget** — known only from a number, never estimated: a `usage:` line, `python3 ~/.claude/hooks/usage.py context --session <id>`, or the author's (status line `Ctx: <N>k`, `/context`) — CLAUDE.md §Context budget discipline: number above the line's budget → `**Budget overrun:** <N>K (план ~<line's budget>K)`; the author says it ran over without a number → `**Budget overrun:** не известно (план ~<line's budget>K)`. Do not recalibrate the remaining sessions; suggest a review.
- **Heavy deviation from the plan body:** warn, record under `**Deviations from plan:**`, do not restructure the map.
- **Plan edited externally during the session** (body vs map ids mismatch) → warn and ask before writing.
- **`git log` fails or no repo:** `**Commits:** —` plus a note that git was unavailable; proceed.
- **More commits than one session plausibly holds** (e.g. 20+ across many areas for a 4-step session) → warn «commit больше, чем ожидалось для S<current>. Возможно, ты пропустил `commit` в одной из предыдущих сессий. Перепроверь или запусти `/plan <PATH> next` сначала — там есть drift detection с опцией ретроспективной записи.» and get explicit confirmation before writing.
