---
name: roadmap
description: "Status report — one page in Russian, in chat: what the background agents are doing, which problem we are solving, what is done on the branch and how, DB schema changes, what is left, bottlenecks and tech debt. `/roadmap [BASE]`. Use when the user runs /roadmap, writes «доложи статус», asks what an agent is busy with, what is happening on the current branch, or where we stopped. Which Spec Kit gate a package needs next is /speckit-gates."
allowed-tools: Bash(~/.claude/skills/roadmap/scripts/context.sh:*), Read, Grep, Glob, ListAgents
---

# Roadmap — status report

Read-only. The skill writes nothing, does not commit, does not run tests and does not fix what it
finds. One text report in chat, in Russian — nothing else.

**Argument:** `/roadmap [BASE]` — the base the branch is compared against. Without it, auto-detected
in the first-existing order `origin/staging` → `staging` → origin/HEAD's branch → `origin/main` →
`main` → `origin/master` → `master`.

## Context

Branch, base, commits, diffstat, migrations, uncommitted changes:
!`~/.claude/skills/roadmap/scripts/context.sh "$ARGUMENTS"`

`BASE: UNRESOLVED` (not a repo, or the given base does not resolve) → print that line to the user
and stop. Never substitute another base: a report about someone else's range is worse than no
report. `BASE: none` (no base exists) → report from the session context and the uncommitted
changes; «Сделано» and «Схема БД» then say that the branch range could not be built.

## Gathering facts

Sources run from cheap to expensive; open the next one only for what the previous ones leave
unanswered. «Осталось» is the exception: it comes from source 4 whenever such a document exists.

1. **Session context.** What was done in this conversation — the only source that answers "which
   decisions were made" without guessing.
2. **The block above.** Commits and diffstat are already collected; do not call git again.
3. **Background agents.** `ListAgents`. A running agent's result arrives later as a task
   notification — do not read its output file. An empty list means there are no agents; that is a
   fact, not a gap.
4. **Plan or spec.** The active package `specs/NNN-*/tasks.md`, `docs/plans/*.md`,
   orchestrate-plan state. "What is left" comes from here — do not infer the remainder from your
   impressions when a document exists. Read only the open items; do not pull the whole file into
   context. Which pipeline gate a package needs next is `/speckit-gates`'s answer, read from
   `gates.sh`: name that command in «Осталось», do not derive the gate state here.
5. **Targeted code reads.** Only when a section would otherwise stay empty: a migration from the
   block above, the docblock of a changed class. Two or three files at most.

**Fresh session** (after `/clear`, no work in context): the first line of the report is «В этой
сессии работы не было, собрано из ветки», then the normal report from sources 2–5. The section
«Как решили» then honestly rests on commit messages and the ADR or spec, not on memory.

**Confidence marking.** Read from git, a file, or stated by the user → a fact, written without
caveats. An unconfirmed inference → prefix `гипотеза:`. No line of the report is invented to fill a
section.

## Report format

Section order is fixed — from what needs a decision now to what can wait. Do not reorder, do not
add sections. Headings are printed in Russian, as named:

1. **Сейчас** — background agents: what is running, at which step, what blocks it. No agents → one line.
2. **Задача** — the problem being solved. One or two sentences, from the spec or the context.
3. **Сделано** — what is implemented on the branch. Behaviour and data, not class names.
4. **Как решили** — the algorithm and decisions taken: what was chosen and which alternative that
   closed. ADR references live here.
5. **Схема БД** — new tables/columns, type changes, indexes, drops. Whether the migration is
   reversible and whether prod needs a manual step (backfill, one-shot command). Schema untouched → one line.
6. **Осталось** — what is not implemented. From the plan or spec, if they exist.
7. **Узкие места** — a query in a loop, N+1, a missing index for a new predicate, a synchronous
   external call on the HTTP path, a blocking migration on a large table, a single point of
   failure. Only what is visible in this diff.
8. **Техдолг** — deliberately deferred: TODO in code, a disabled test, a temporary solution, an
   open checklist item.

**Budget — one page, about 40 lines.** A section that holds more than fits shows the most important
items and ends with «и ещё N» plus the file that lists the rest: a silent cut reads as a complete
list. A bullet is one line — this deliberately overrides `~/.claude/rules/response-style.md`'s two-to-three-sentence
list items and its summary paragraph before details: «Сейчас» and «Задача» are the opening, the
report has a fixed budget, and the one-liners are what keeps it on one page. A
section with no facts prints as one line «— нет»: the order stays stable and it shows the question
was asked, not forgotten.

Identifier glosses at first mention and no closing summary: `~/.claude/rules/response-style.md`
(§First mentions, §Register).
