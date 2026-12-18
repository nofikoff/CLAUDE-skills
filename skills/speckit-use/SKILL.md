---
name: speckit-use
description: "Pin a Spec Kit package (specs/NNN-<slug>) to the CURRENT session, so parallel sessions stop taking the shared `.specify/feature.json` from each other. Use when the user runs /speckit-use NNN|clear|list, asks to switch the session to another feature, asks «над какой spec работает эта сессия» (which spec this session is on), complains that speckit commands went to someone else's package, or when a speckit command other than /speckit-specify is about to write .specify/feature.json. Session id, title and transcript are /session-id."
allowed-tools: Bash, Read, Glob
---

# Speckit-Use Skill

**Argument:** `"$ARGUMENTS"` — a number (`22`, `022`), a package path (`specs/022-example-feature`),
a slug fragment (`example`), `clear`, `list`, or empty.

Why the pin exists, what the hook does with it and what it overrides:
`~/.claude/rules/speckit-session-feature.md`.

## What to run

```
~/.claude/skills/speckit-use/scripts/pin.sh show          # what is pinned now
~/.claude/skills/speckit-use/scripts/pin.sh set 022       # pin to this session
~/.claude/skills/speckit-use/scripts/pin.sh clear         # fall back to the shared feature.json
~/.claude/skills/speckit-use/scripts/pin.sh list          # every pin on this machine (who holds what)
```

Dispatch: empty → `show`; `clear`/`list` → the command of that name; anything else → `set <arg>`.
The script prints its own result — quote its output, do not paraphrase it.

Exit `2` is either an ambiguous argument (the script lists the candidates; ask the user which one)
or a dead path / a path that is not a `specs/` package directory. Never choose for the user.

After `/speckit-specify` there is nothing to run: the hook has already pinned the session (rule
file above).

Only `pin.sh set` prunes pin files older than 30 days; `show`, `clear` and `list` delete nothing.

## What the skill does not do

- Does not create a package — that is `/speckit-specify`.
- Does not switch the git branch: Spec Kit core creates no branch (`~/.claude/CLAUDE.md`, Spec Kit
  command set, `/speckit-specify` — the version it was checked on lives there), and the pin is not
  tied to one.
- Writes nothing into the repository.
