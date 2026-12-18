<!--
Sync Impact Report
- Version change: 1.0.0 → 1.0.1 — VII points at the .gitignore whitelist instead of its own list of roots,
  which had fallen behind it (vendor/, specs/, mcp/, .specify/, .claude/, statusline-command.sh)
- Modified principles: VII Plan scope is the authored root (wording)
- Added / removed sections: none
- Templates requiring updates: none
- Deferred placeholders: none
-->

# ~/.claude Constitution

Pointer file: a principle is one line of what it constrains plus the section that already states it.
The rule text lives in that section only. Two principles have no source in the repo and are stated here.

## Core Principles

### I. Live configuration
Every running Claude Code session reads this directory the moment a file is saved, so no branches and no worktrees: everything lands on `main`, and an edit that would leave a skill half-consistent between two saves is made as one write. *No source in the repo — stated here.*

### II. Single source for skills and agents
User-level `skills/` and `agents/` are the only copies; project-level copies that `specify init` or a plugin writes are removed, never merged. *No source in the repo — stated here.*

### III. One rationale, one canonical home
A skill or agent cites the reference file, never restates it → [CLAUDE.md §CLAUDE.md & agent-contract docs](../../CLAUDE.md) and [§Code Comments](../../CLAUDE.md).

### IV. Latin script for tech terms
Applies to skills, hooks and the literals they parse → [rules/response-style.md §Terminology](../../rules/response-style.md).

### V. Density
A line carries information or it goes → [rules/prose-density.md](../../rules/prose-density.md).

### VI. Writes go through Edit/Write, never Bash
`PostToolUse` hooks match `Edit|Write`, so a shell write skips every guard → [rules/tool-discipline.md §Bash writes never substitute for Edit/Write](../../rules/tool-discipline.md).

### VII. Plan scope is the authored root
`tasks.md` names the authored roots — the whitelist in [.gitignore](../../.gitignore), see §Scope of this repository — never the subtrees one step expects to touch → [rules/plan-scope.md](../../rules/plan-scope.md).

## Scope of this repository
What is authored is the whitelist in [.gitignore](../../.gitignore); everything else here is written by Claude Code and is not a subject of any spec.

## Workflow
The pipeline and its gates → [CLAUDE.md §Spec-driven development](../../CLAUDE.md). Commits → the `/commit` skill.

## Governance
An amendment is a new version of this file (semver: principle removed or redefined — MAJOR, added — MINOR, wording — PATCH) plus a line in the commit. `/speckit-plan`, `/speckit-tasks` and `/speckit-analyze` validate against it.

**Version**: 1.0.1 | **Ratified**: 2026-09-19 | **Last Amended**: 2026-11-09
