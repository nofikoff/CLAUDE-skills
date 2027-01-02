---
name: close
description: "Close the current session: save its findings into the project's local memory (docs/_local/), fix the project docs its work made stale, close the driving plan/spec/techdebt doc, run the repo's closing gates when code changed, commit whatever this session left uncommitted, stop its background processes, and answer whether the session can be closed. Use when the user runs /close, or says «эту сессию можно закрыть», «закрываем сессию», «сохрани находки в локальной памяти», «подправь документы и закрывай»."
---

# Close Skill

**Arguments:** "$ARGUMENTS" — optional free text: what the author considers the session's main result. It steers step 2, nothing else.

User-facing text is Russian (`~/.claude/rules/response-style.md`); this file and the files it writes follow their own genre's rules.

The author runs this tired, at the end of the work. So it runs start to finish without questions, except the two stops named below. A decision the repo or this conversation already answers is taken and reported, never asked.

## 1. What this session touched

```bash
~/.claude/skills/close/scripts/touched.sh
```

The script reads this session's transcript, subagents included. It lists every file written through Edit/Write/NotebookEdit, grouped by repository, with its `git status` and the commits since the session started. Use it as the inventory: `git status` cannot tell this session's changes from those of parallel sessions in the same checkout. A file written through Bash is invisible to it, and `~/.claude/rules/tool-discipline.md` is why that should not happen. Also take the session-start `gitStatus` snapshot from this conversation's context. A file that was already dirty in that snapshot is **mixed** (step 6).

No files written, nothing learned → skip to step 7, then a two-line report (step 8).

## 2. Findings → local project memory

**Location:**

- `docs/_local/memory/MEMORY.md` exists → write one file per fact into `docs/_local/memory/`, and add one index line `- [Title](file.md) — hook`.
- Otherwise → write `docs/_local/YYYY-MM-DD-<slug>.md`.
- Either way, `git check-ignore` the path first. Not ignored → **stop and ask** (stop 1).
- Never write the auto-memory under `~/.claude/projects/*/memory/`, and never `docs/wiki/` unless the repo's `CLAUDE.md` still maintains it.

**Worth saving:** a future session would need it and cannot get it from code, git log or committed docs. That includes:

- gotchas and measurements found the hard way;
- the author's decisions and preferences stated in this conversation;
- access details;
- open questions, and where the work stopped (the exact next step);
- bugs noticed but not fixed, when they are too small for a techdebt entry.

**Not worth saving:** a retelling of the commits; anything step 3 puts into a committed doc. One fact has one home, and the committed doc wins.

Read the index first, update an existing file instead of writing a near-duplicate, and delete a memory this session proved wrong. After a compaction, the summary plus the transcript are the source. `grep` the transcript for the author's corrections rather than reconstructing them.

## 3. Project docs this session made stale

Only drift caused by this session's work. No unrelated doc refactoring, and `~/.claude/CLAUDE.md` §Documentation is the routing:

- **A contract changed** (API, payload, schema, a doc others read) → update the document describing it, and name the change for the consuming side in the report.
- **A gotcha or invariant** a senior who read the code would still not know → the repo's `CLAUDE.md`, under its litmus.
- **A decision that closes off an alternative** → an ADR. The number comes from get-id; the form follows `/docs-for-agents` §ADR contract.
- **A bug found and not fixed** → a techdebt entry under the repo's techdebt contract (`Closes when`, `Affects`).
- **Product knowledge, in a frontend repo** → it belongs in the backend repo. Name it in the report as an ask; do not write into another repo.

## 4. Close the driving document

When the work was driven by a document, closing it is part of this step:

- **A plan in `docs/plans/`** → `/plan <PATH> commit`. It writes the Progress Log and commits a dirty tree through `/commit`, which covers step 6 for that repo. So when this session changed code, run step 5 before it, and name to `/commit` the files that stay out: a red intention and what step 6 excludes.
- **A Spec Kit package** (pinned via `/speckit-use`, or named in the conversation) → `tasks.md` checkboxes match what was built. A finished package → name `/speckit-retire NNN` in the report; do not run it.
- **A techdebt entry** → update or close it.

**Checks due on a later date** — whatever this session's answers, memory notes or `tasks.md` leave to be verified on a later day → file each through `/later` now, rehearsal included, and write the task id beside the open item. `later.py list` first: it may be there already. A date left only in a note is a check nobody makes.

**Debt this session reached** — always, when the repo has `docs/techdebt/`, driving document or not. Only the debt the session's paths reach, never a whole-repo audit: that is `/speckit-revision`'s, run before every package, and here it would turn into questions the author cannot answer at the end of the day.

1. `python3 ~/.claude/skills/speckit-revision/scripts/revision.py scan --repo <repo> --area <the touched paths of step 1> --json`.
2. An entry whose `Closes when` came up, or whose `Affects` code this session removed → close it now under the techdebt contract (`git rm` or move to `## Closed`, its citations and `techdebt:` pointers in the same commit). Closed on evidence only — the scan's verdict or the deleted code, never "probably done".
3. Every other entry the scan matched → one line in «Не закрыто» of the report: the entry and whose decision it waits on. Not asked here.
4. A file under `docs/techdebt/` that this session wrote → check its form: every open item carries `Closes when` and `Affects`. The scan hides a `Postponed until` entry, so this is the check that still sees it. Missing headers → one line in «Не закрыто»; written by this session → fix them.

## 5. Gates — only when this session changed code

Code here means any touched path outside `docs/`, `specs/` and `*.md`. Run the closing gates the repo's `CLAUDE.md` names; no list there → the test, typecheck and lint commands its `package.json` / `Makefile` / `composer.json` define.

- **Red on a file this session did not touch** → foreign; report it, do not fix it.
- **Red on own code** → fix it per `systematic-debugging`. Not fixable now → that intention is not committed, the verdict is «нет», and the failure goes to step 2 or a techdebt entry.

## 6. Commit what this session left uncommitted

Always, without asking. Scope is the touched files with a status other than `--`/`!!`, in every repository the script listed (`~/.claude` included), minus:

- **mixed files** — dirty at session start, or carrying hunks this session did not write. Committing them whole ships someone else's work under this session's message. Leave them, and list them in the report with the reason;
- secrets and half-finished work, per `/commit` §Rules.

Grouping, format and rules are `/commit`'s (`~/.claude/skills/commit/SKILL.md`). This is its "called from another skill's procedure" case: the commit holds exactly these files, and the rest of the tree is not this skill's to resolve. Commit before the report, after steps 2–5, so the doc edits land with the code they describe. Never push, never create or switch a branch.

## 7. Clean up after itself

- Stop this session's background shells, `Monitor`s and dev servers (`TaskStop`, or `kill` by the pid this session started).
- Delete this session's scratchpad leftovers.
- Leave alone, and list in the report: `CronCreate` jobs (they were created to outlive the session), worktrees (they may hold work), and Playwright tabs (the author closes them).

## 8. Report

The first line is the verdict: «Сессию можно закрыть: да», or «Сессию можно закрыть: нет — <причина>». It is «нет» when:

- own work remains uncommitted (mixed files, a red gate);
- a running process is still needed;
- a question waits on the author (stop 2: it goes here, as the verdict, not as a mid-run question).

Then, short and only the non-empty blocks:

- **Память** — what was saved, updated or deleted, one line each.
- **Документы** — what was edited, plus the line for the consuming side when a contract changed.
- **Коммиты** — hash and subject, per repository.
- **Гейты** — what ran and its result, or «код не менялся».
- **Не закрыто** — mixed files, foreign reds, a finished package for `/speckit-retire`, asks to the backend repo.
- **Правила** — a correction the author made this session that repeats, or has no rule behind it in `~/.claude/rules/` or `~/.claude/CLAUDE.md` → a proposed wording and the file it belongs in. Proposed only; editing the rules is the author's call.
- Last line: `claude --resume <session-id>`.
