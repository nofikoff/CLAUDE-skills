---
name: sleep
description: "Save the list of this project's live Claude Code sessions into docs/_local/open-sessions.md of the project, overwriting the previous snapshot, so /wakeup can print their resume commands after a reboot. Use when the user runs /sleep, or says they are about to reboot / shut down / restart and wants the open sessions saved («сохрани сессии», «ухожу в перезагрузку»)."
allowed-tools: Bash
---

# Sleep Skill

Run from the project, print its stdout as-is in a code block, nothing else:

```bash
~/.claude/skills/sleep/scripts/sleep.sh
```

- Source is `~/.claude/sessions/<pid>.json` — Claude Code's registry of running sessions; a file whose pid is dead is skipped.
- Scope is this project only: a session's `cwd` equals the main checkout root or lies under it (worktrees included). Sessions of other repos are not saved — run `/sleep` in each of them.
- The current session is included and marked «(сохраняла)».
- `docs/_local/open-sessions.md` is overwritten; older `docs/_local/*-open-sessions.md` snapshots are deleted.
- The commands block of that file is the contract `/wakeup` parses — change both scripts together.
- Non-zero exit → print its stderr line. A «не в .gitignore» warning → tell the user, do not edit `.gitignore` unasked.
