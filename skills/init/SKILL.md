---
name: init
description: Bring the current repo to the ~/.claude baseline — Spec Kit, constitution, ADR contract, docs, get-id, .gitignore — or, with `check`, only report where it stands. Replaces the built-in /init. Use on /init, /init check, «проверь репо на соответствие», «что не так с проектом по моим правилам», a repo opened for the first time, or before the first task in an unfamiliar repo. A new or unfamiliar repo starts here even when the ask names only its docs; docs alone in a known repo → /docs-for-agents.
---

## Arguments

**Arguments:** "$ARGUMENTS"

- empty → report, then converge: every write behind the user's approval, rows already `ok` skipped silently, so a re-run is cheap.
- `check` → report only. Nothing is written, no file either unless the user asks for one.

This skill shadows the built-in /init on purpose (a personal skill wins on a name clash; checked on
Claude Code 2.1.287). The built-in writes a CLAUDE.md describing the code, which
`~/.claude/CLAUDE.md` §CLAUDE.md & agent-contract docs forbids.

## Baseline at load

!`~/.claude/skills/init/scripts/baseline.sh; echo "exit=$?"`

TSV: `check · status · evidence · fix`. Status is `ok | warn | fail | n-a`, or `pending` where only
the model can decide. The script is read-only and offline; re-run it rather than re-checking any row
by hand.

## 1. Settle the pending rows

- **`get-id`.** `resolve_project` with the origin from the evidence column.
  - Registered, both `ADR` and `spec` types enabled → `ok`, evidence = project key and next numbers.
  - Not registered → `fail`, fix `register_project`. Its tool description says how to count the last
    number taken across all branches; that call is outward-facing and gets its own approval.
  - A type missing or the project retired → `fail`, fix: get-id admin. `project_private` → `fail`,
    and stop there: never register or number someone else's project.
  - No get-id tools in this session → `n-a`, evidence «get-id MCP not connected»; the call itself
    errors (`ECONNRESET`, timeout) → `warn` with the error, fix: reconnect via `/mcp` and re-run.
- **`speckit.constitution`.** Read the file against the pointer-file rule of `~/.claude/CLAUDE.md`
  §Spec-driven development; a principle that breaks it → `warn`, name those principles.
- **`speckit.branch-hook`.** Read each listed command,
  `.specify/extensions/<extension>/commands/<command>.md`. Extension `?`, or no such file → read it
  where /speckit-specify invokes it: the command with dots turned into hyphens, as a skill or command
  of the project (`.claude/skills/`, `.claude/commands/`) or the personal one (`~/.claude/…`).
  - One that creates or switches a branch → `fail`, fix column as printed.
  - A command found nowhere → `warn`, evidence «hook command not found: <command>»; never `ok`,
    since what it would do is unread.
  - Every command read and none branches → `ok`.

## 2. Report

One table in chat, in Russian, sorted `fail → warn → ok → n-a`. More than five `specs.NNN-*` rows →
show only the `specs.packages` summary row and offer the list. Under the table, **next steps in the
execution order of §3**, each naming the command that does it. Stop here with `check`.

## 3. Converge

Show the action list derived from the `fail`/`warn` rows and take one approval for it. Items marked
**own approval** below are confirmed separately even inside an approved list.

1. **Not a git repo** → `git init`, own approval.
2. **`.gitignore`** — append the missing `docs/_local/` and `.playwright-mcp/` lines.
3. **Spec Kit.**
   - `speckit.install` fail → the command in the fix column. Its `--force` merges into a non-empty
     tree, so require a clean `git status --porcelain` first, or the user's word to proceed on a
     dirty one. It writes project-level `.claude/skills/speckit-*`, which the personal
     `~/.claude/skills/speckit-*` shadow. Whether they stay is the repo's question, not the
     install's: `git log --format=%ae | sort -u` names another author → they stay and are committed,
     because a colleague's session has no personal set. The author alone, or no commits yet →
     `rm -rf .claude/skills/speckit-*` right after the install and after every
     `specify integration upgrade claude`, which writes them back. On 2026-10-04 they landed in a
     solo bot repo, and the author asked why, since Spec Kit is installed globally.
   - `speckit.no-persist` warn → `specify integration upgrade claude`. It refuses when a managed file
     was modified locally: show that list; `--force` only on the user's word, **own approval**.
   - `speckit.branch-hook` fail → the fix column's `specify extension disable <extension>`. It takes
     the extension's other hooks and commands with it; for `git` those are auto-commits, which
     `/commit` replaces. Never a hand-set `enabled: false`: `specify extension update` sets it back
     to true. An entry with no extension (`?`) has nothing to disable it → delete that entry from
     `.specify/extensions.yml`, **own approval**.
   - `speckit.constitution` fail or warn → `/speckit-constitution`, pointer-file rule above.
   - A repo document prescribing another process (a proposal template, a `changes/` folder,
     OpenSpec) stays untouched — §Spec-driven development; name it in the final report.
4. **get-id** → `register_project`, **own approval**; anything else is the admin's and is reported.
5. **Documentation** → `/docs-for-agents`. `init` when both `claude.md` and `docs.skeleton` fail;
   otherwise its full cycle, which carries its own audit-and-approval pause. That one pass owns every
   `claude.md`, `docs.*` and `adr.*` row. Two of them are decisions, not edits:
   - `adr.template` differs → reconcile with the user. A repo can be ahead of the canon (work-backend
     is), and overwriting drops grammar its own contract tests parse.
   - `numbers.unique` → renumbering a merged ADR or package breaks its citations; report it, the
     author decides.
6. **`specs.*` packages** — report only. /init never runs the Spec Kit pipeline on a package; a merged
   package with open gates is a `/speckit-retire` candidate, an unmerged one continues with the fix
   column's command.
7. **`docs.headings`** — no action: headings are translated when the file is next touched.

Then re-run `baseline.sh`, show the final table, and say for every row still not `ok` why it stays.
No commit — that is `/commit`, after the user's word.

## Not checked

Prose style, code comments, commit messages. No mechanical check catches them, and a check that
never fires reads as control that is not there.
