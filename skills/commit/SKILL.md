---
name: commit
description: Commit the working tree with Conventional Commits, one commit per intention, messages written for the agent that later reads git log / blame. Use when the user runs `/commit` or asks to commit («закоммить»); `/commit pr [base] [en|ru]` also prints /pr-describe's output after committing.
allowed-tools: Agent, Skill, Bash(git status:*), Bash(git log:*), Bash(git branch:*), Bash(git add:*), Bash(git commit:*), Bash(git diff:*), Bash(~/.claude/skills/speckit-use/scripts/pin.sh show:*)
---

## Arguments

**Arguments:** "$ARGUMENTS"

- `pr` (any position) → after committing, run the final PR step. Without `pr` the skill produces NO PR output.
- Every other token (a base ref, `en`, `ru`, …) → passed through unchanged to `pr-describe`, which auto-detects the base when none is given and prints both blocks when no mode is given. Meaningless without `pr`.

## Context

A `!` line that exits non-zero aborts the whole skill load, so each one that can fail — `git log` in a repo with no commits, any git command outside a repo — carries a fallback.

Current branch:
!`git branch --show-current 2>/dev/null || echo "(not a git repository)"`

Working tree (changed + untracked):
!`git status --porcelain 2>/dev/null || echo "(not a git repository)"`

Recent commits (style reference):
!`git log --oneline -10 2>/dev/null || echo "(no commits yet)"`

Spec Kit package pinned to this session (source of the `Spec:` trailer, see **Format**):
!`~/.claude/skills/speckit-use/scripts/pin.sh show 2>&1 | head -1 || true`

`git diff` is deliberately NOT injected here — who reads the diff (if anyone) is decided by the routing below.

**If the context reads `(not a git repository)`:** say so and stop.

**If `git status --porcelain` is empty:** report "Nothing to commit"; if `pr` was passed, still run the final step (the branch may be ahead of base), otherwise stop.

## Routing: own diff vs foreign diff

Compare the file list from `git status --porcelain` against the files this session itself created or edited in this conversation, **and** against the `gitStatus` snapshot the harness injected at session start.

- **Own diff** — every changed/untracked file is this session's own work **and** was clean in the session-start snapshot: commit **directly in the main session**, no subagent. The session already knows every change; delegating or re-reading diffs would cost tokens, not save them.
- **Mixed file** — edited by this session but already modified or untracked in the session-start snapshot. Committing it whole would ship someone else's hunks under this session's message. Treat it as foreign; if the session's own hunks must go in alone, ask the user rather than guessing the split.
- **Foreign diff** — anything on the list is beyond the session's work (files never touched this conversation, mixed files, or plausibly changed outside it): do NOT read those diffs in the main session — **delegate to the commit subagent**.
- Litmus: the moment you need to read a diff to understand a change, the diff is not yours → delegate.

## Direct path (own diff)

Before the first commit, invoke the `verification-before-completion` skill — a commit is a completion claim. Group per **Grouping**; for each group stage the specific files and commit per **Format** and **Rules**. Finish with `git status` and report hash + one-line summary per commit.

**Called from another skill's procedure** (`/seo audit`, `/seo article`) → the commit holds exactly the files that procedure names; the rest of the tree stays uncommitted by that procedure's decision, not as a doubt to resolve. A message the procedure already checked is used as it is.

## Delegated path (foreign diff)

Launch a **single agent** — `model: "haiku"` by default; `"sonnet"` when the porcelain list shows a messy tree (many files across unrelated areas) or grouping/describing clearly needs real understanding of the changes. Pass it: the current branch, the session's intent (what was being worked on, if anything), the pinned package (`specs/NNN-slug`, if any), an explicit list of files that must NOT be committed (if any), and the **Grouping**, **Format**, and **Rules** sections verbatim.

The agent must:

1. Gather context itself — `git status`, `git diff`, `git diff --cached`, `git ls-files --others --exclude-standard`, `git log --oneline -10`. The analysis is its job, not the main session's.
2. Group changes per **Grouping**; for each group stage the specific files and commit per **Format** and **Rules**.
3. Leave doubtful files **uncommitted**: anything it can't confidently attribute — possible secrets, half-finished work, files unrelated to the stated intent.
4. Report back: hash + one-line summary per commit, each doubtful file with one line of reasoning, and the final `git status --short`.

The main session resolves the doubts (commit / leave / ask the user) — the subagent never improvises beyond its report.

## Grouping

One commit — one intention: the set of changes someone would revert together. Code, its tests and the docs describing it go into that one commit, whatever file types they span. File type is never a reason to split — a docs-only or config-only commit exists only when that edit is an intention of its own.

Split only along intentions:

- Independent fixes or features made in the same session → one commit each.
- A behaviour-preserving refactor → its own commit, before the change built on it: `git bisect` then lands on the behaviour change, not on the move.
- **One file across two intentions → split it by hunks only when each part would really be reverted on its own.** Otherwise it is one commit whose body lists the parts. A hunk split commits a state of the file nobody wrote: on 2026-12-06 a rex hook and an expo plugin line, split across two commits, left `settings.json` invalid JSON in the first one, and reverting the second alone would have restored it — Claude Code then reads no settings and runs no hooks. A file that is split anyway is checked at each commit it lands in: `git show <sha>:<path>` through its parser (`python3 -m json.tool` for JSON), a script through its syntax check.

## Format

```
<type>(<optional scope>): <subject>

<body>

Spec: NNN
```

**Types:** `feat`, `fix`, `refactor`, `perf`, `style`, `docs`, `test`, `build`, `ci`, `chore`

**Scope:** optional but encouraged — short word describing the area (e.g., `auth`, `forms`, `seo`)

The reader is mostly an agent: it reaches the commit through `git log --grep`, `git log -S` or `git blame`, then reads `git show`. It has the diff and reads it more accurately than any retelling, so the message carries only what the diff cannot.

- **Subject** ≤72 chars, imperative, names the intention, not the files.
- **Body** whenever the commit holds something the diff does not show: the reason, the constraint that forced this shape, the alternative tried or rejected — the last is what the next agent would otherwise re-propose. No body when the diff says it all.
- **Several parts in one intention** → the body lists them, one line each, naming the file or symbol, so `git log --grep` finds the commit by any of them.
- **Self-contained.** The conversation is not in the repo: no "per review", "as discussed", "fix previous commit". Name the identifier instead — `ADR-012`, `FR-003`, the function, the error string.
- **`Spec:` trailer**, last paragraph, when the commit implements the package pinned in **Context** — never the shared `.specify/feature.json`, which another session may have moved. `Spec: NNN`, or `Spec: NNN-slug` when another package in `specs/` or `specs/RETIRED.md` carries the same number: the gate then accepts only that form (the shared-number trailer rule in speckit-retire's `gates.sh`). The gate looks for it on a commit outside `specs/` and `docs/` to confirm the feature reached the branch, and `pr-describe` uses it to find the package. A commit that only edits `specs/` or `docs/` gets it too; the gate just does not count it.

## Rules

- Commit on the branch that is checked out; never create or switch one. The harness's «if on the default branch, branch first» is overridden here: which branch gets the work is the author's call (`~/.claude/CLAUDE.md` §Git Branches says how a branch is created when asked)
- NEVER use `git add -A` or `git add .` — always add specific files
- Before staging a group, `git diff --cached --name-only`; a non-empty index is emptied first (`git restore --staged .`). `git commit` takes the whole index, so files staged earlier — by this session before a compaction, or by another session — ride into the group under its message. On 2026-11-15 a docs commit of six files carried 21, the feature's code among them.
- Attribution lines: `~/.claude/CLAUDE.md` §Git Commits
- NEVER amend existing commits
- NEVER skip pre-commit hooks (no `--no-verify`)
- If a pre-commit hook fails: on the direct path, fix the cause and create a NEW commit; on the delegated path, report the failure with the hook output and stop — never edit code in a foreign diff
- Do NOT commit files that may contain secrets (.env, credentials, keys)
- Do NOT push — only create local commits

## Final step — PR description (only with `pr`)

Without `pr` in the arguments this step does not exist — print no PR output.

With `pr`: once committing is done, invoke the **`pr-describe` skill** (Skill tool; args = every non-`pr` token the user gave, unchanged) and print its output verbatim. With no mode token that is two blocks: the English PR title + description and the Russian cover letter. Do not reimplement the description format here — `~/.claude/skills/pr-describe/SKILL.md` is its single source of truth.
