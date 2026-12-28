---
name: plan-fix
description: Apply the /plan review in this conversation to the plan and to the Spec Kit package it belongs to — every finding, recommendations included — and leave the steps orchestrate-ready (canonical headings + plan-meta). Document-only; applying a code review is /review-fix. Use when the user runs `/plan-fix` or `/plan-fix PATH` after a /plan review.
---

# Plan-Fix Skill

Companion to `/plan`. `/plan PATH` prints a review of a plan document in the conversation; `/plan-fix` applies that review **to the documents the review is about** — the plan file plus, when the plan lives in a design package, the artifacts of that package — and leaves the plan `/orchestrate-plan`-ready. It never edits code, tests, or lint config.

**Argument:** optional path to the plan file. Normally invoked bare: the plan and its review are found in the conversation. An explicit PATH only disambiguates when several plans were reviewed this session.

**Output language: Russian** for all user-facing text. Identifiers, file paths, framework/library names, technical terms and structural markers inside the documents (`## Session Map`, `## Progress Log`, `### Step N.M:`, `plan-meta`, `FR-001`, `SC-002`) keep their original form.

**Plan format** — step headings, `plan-meta` keys, gate-command discovery: `~/.claude/skills/orchestrate-plan/references/plan-format.md`.

---

## 0. Locate the plan, the review, and the artifact set

1. **Find the review** — the most recent `/plan` review-mode output in the conversation (`# Ревью плана: <file>` with `## Вердикт`, `## Критические замечания`, …). Several reviews of the same plan → the latest supersedes the rest. Reviews of different plans are independent; one run targets one plan.
2. **Resolve the plan PATH:**
   - Explicit `/plan-fix <PATH>` → resolve it as `/plan` does (absolute / relative / `~` / bare-filename `<CWD>/docs/<filename>` fallback). Must exist.
   - Otherwise → the PATH of the `/plan <PATH>` invocation that produced the chosen review (the command the user typed, not the review's `<file>` label). Several plans reviewed and no PATH → ask which one.
3. **Review gate.** No `/plan` review in the conversation → STOP with «`/plan-fix` работает только с review плана от `/plan`. В этой сессии его нет — сначала запусти `/plan <PATH>`.» Never fall back to fixing code or guess a plan file.
4. **Resolve the artifact set** — the other documents this run may edit, determined by where the plan lives, never by what a finding asks for:
   - **Design package** (the plan is `tasks.md` inside `specs/NNN-<slug>/`, or its own directory holds sibling design documents): every `.md` in that directory tree **except the plan** — typically `spec.md`, `plan.md`, `research.md`, `data-model.md`, `quickstart.md`, `contracts/*.md`, `checklists/*.md`.
   - **Standalone plan** (e.g. `docs/plans/2026-05-09-foo.md`): empty — the plan file only.
   - **Never in the set:** `CLAUDE.md`, `AGENTS.md`, `docs/domains/**`, `docs/adr/**`, `docs/techdebt/**`, `.specify/memory/constitution.md`, `README.md`, `gates.md` (the package's gate ledger — append-only evidence written only by `/speckit-gates record`), and anything outside the plan's own directory tree. That is long-lived project memory, updated by the plan's closeout step together with the code; a finding aimed at it becomes a plan task, not an edit.
5. Read the plan in full, and each artifact the review cites, before editing anything.

## 1. Parse the review into a work list

| Review section | What `/plan-fix` does |
|---|---|
| `## Критические замечания` | fix at the target (plan body or artifact — §1a) |
| `## Важные замечания` | fix at the target |
| `## Рекомендации` | **apply too** — the scope is every finding, not just blocking ones |
| `## Чего не хватает` | add the missing steps/sections at the target |
| `## Готовность к /orchestrate-plan` | apply the heading and plan-meta rewrites (§4) |
| `## Сильные стороны` | informational — nothing to do |

Each finding cites a section/line and a proposed fix — that pair is the change spec.

### 1a. Route each finding to its target document

- **The plan's own structure** — step order, a missing step, a wrong path in a task, absent gate commands, a no-op task → edit the **plan**.
- **A statement of contract, requirement, decision or arithmetic** — a functional requirement, an acceptance criterion, an entity/field definition, an API example, a research decision, a quickstart claim → edit the **artifact** that states it, and the same edit in every artifact repeating the fact: a renamed field or withdrawn requirement has one truth across the package.
- **Both** — a corrected contract that also changes how it is built (e.g. a renamed DTO field) → fix the artifact *and* the task wording; one finding, two edits.

**Never convert an artifact fix into a plan task:** the implementer would read the false statement first and the correction second, and every downstream task inherits the false version. A "correct the artifacts" step belongs in the plan only for artifacts outside the set.

## 2. Enumerate the scope first

Before any edit, print one line per review item — each critical, important, recommendation, missing piece and orchestration-readiness rewrite — in the review's own wording, naming the target document when it is not the plan. Mandatory even for a single finding. Then work the list in order and report each item as it closes; a sub-issue surfacing mid-fix is added to the list out loud before you work it.

## 3. Apply every finding

Scope: **all findings** — Критические + Важные + Рекомендации + Чего не хватает, each at its target (§1a).

- Fix contradictions, ordering problems and wrong assumptions by rewriting the text the finding cites; add what «Чего не хватает» names.
- Keep edits **surgical** — change what the finding points at; don't reflow untouched sections.
- Pick the most architecturally correct fix, grounded in the codebase and the project's `CLAUDE.md` the way `/plan` grounded the review. Decide from project conventions; never ask how to implement.
- **Trade-off findings** (tagged «trade-off, не баг», two valid directions): apply only if `CLAUDE.md` or the codebase points to one; otherwise leave the document and list the item under «Требует решения автора».

### 3a. Editing artifacts: what changes and what does not

- **Withdrawing a requirement** (FR/SC/US/acceptance scenario the review overturned): delete and renumber siblings only when the numbering is sequential and nothing references the removed id. Cited elsewhere in the package → keep the number and mark it withdrawn with a one-line reason; a dangling `FR-012` is worse than a gap.
- **Rewriting a decision** in `research.md`: replace decision and rationale, and move the overturned decision into "Alternatives considered" with why it lost — a record with no trace of the change gets relitigated.
- **Contract shape** (`contracts/*.md`, `data-model.md`): rename/add/remove fields in every example, table and payload at once — a JSON sample with the old name is the copy an implementer pastes.
- **Never touch** an artifact's lifecycle keys (`**Status**`, `**Created**`, `**Input**`, `**Feature Branch**`) or its template scaffolding headings — the user's to flip.
- **Only settled changes.** Encode a contract change when the review states it as a decision, including one settled through its clarification questions. A finding that only raises a fork is a §3 trade-off.

### 3b. Consistency sweep (design packages only)

After the artifact edits, re-read the plan against them:

- A task describing the old contract (old field name, withdrawn requirement, removed step) → update its wording.
- A task whose only content was "fix the artifacts" → delete it; it was just done.
- A term the fixes introduced → the plan uses it, not the superseded one.

What the sweep changed goes into the summary under **Сверка**.

**Documents only.** Never implement what the plan describes, even when a finding reads "do it manually in one commit"; implementation is `/orchestrate-plan` or a direct request.

## 4. Make the plan orchestrate-ready (always)

Every run, whatever the review's readiness section said. Plan file only — artifacts carry no steps.

**4a. Step headings.** A heading already matching a canonical pattern (plan-format.md §Step headings) stays byte-identical. Rewrite only non-canonical step headings (`## Шаг 1 — …`, `### Реализация репозитория`, prose or bulleted steps) into the default target form, numbered to match the surrounding steps. If a `## Session Map` or `## Progress Log` references an id the rewrite would change, STOP and report it instead — renumbering desyncs the execution log.

**4b. `plan-meta` per step** (plan-format.md §`plan-meta`). Add a block under each heading lacking one; keep existing blocks and only fill gaps:

- `allowed_paths` — the repo's source root plus the doc trees the step writes, per `~/.claude/rules/plan-scope.md` — never an enumeration of the files this step's body names. A step that writes only documents keeps its narrow doc globs.
- `gate_commands` — the REAL commands, derived per §Gate-command discovery; omit a field you cannot derive rather than invent it.
- `tier` — write `tier: strong` where the step body matches the keyword heuristic in `~/.claude/docs/subagent-routing.md` §Tier heuristic (read the list there; it has no other home). Never overwrite an existing `tier`, `tier: standard` included. Writing it changes nothing at dispatch — the orchestrator applies the same heuristic — it makes the call visible and editable before the run.

## 5. Summary (Russian)

After every item is closed, print:

- **Готово** — one bullet per finding, grouped `Критические` / `Важные` / `Рекомендации` / `Добавлено`, each naming the file and section changed.
- **Артефакты** — each artifact edited: file → what changed. Omit for a standalone plan.
- **Сверка** — what §3b reconciled (omit when nothing).
- **Orchestrate-ready** — headings canonicalized (before→after), plan-meta added (which steps), `tier: strong` set (which steps, which keyword). Nothing needed: «уже был готов».
- **Gate** — design packages only, and only when an artifact (not just the plan) changed: one line that `/speckit-analyze` now describes a version of the artifacts that no longer exists, and re-running it is the cheap way to learn whether the fixes contradict each other. Nothing is written to `gates.md`: no run happened here.
- **Требует решения автора** — trade-offs deliberately not applied (omit if none).
- **Открытые вопросы / tech debt** — items the review flagged as deferred or out of scope (omit if none).

## Rules

- Edit ONLY the plan file and its artifact set (§0.4).
- Never run `/plan next`, `/plan commit` or `/orchestrate-plan`; execution is a separate, explicit step.
- Work autonomously — no confirmations, no partial passes. The only stops are §0's (no review in the conversation, a plan path that cannot be resolved) and the renumbering guard (§4a); a trade-off fork is listed under «Требует решения автора» (§3) and the pass goes on.
- Never commit; that is the user's or `/commit`'s.
