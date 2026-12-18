---
name: wakeup
description: "Print the Claude Code sessions /sleep saved for this project as ready-to-paste `claude --resume <id> --dangerously-skip-permissions` commands. Use when the user runs /wakeup, or after a reboot asks to restore / reopen the saved sessions («открой сессии», «какие сессии были»)."
allowed-tools: Bash
---

# Wakeup Skill

Run from the project, print its stdout as-is in a code block, nothing else:

```bash
~/.claude/skills/wakeup/scripts/wakeup.sh
```

- Reads `docs/_local/open-sessions.md`; without it, the newest `docs/_local/*-open-sessions.md` (snapshots written by hand before `/sleep` existed).
- A session that is running right now is printed commented out — resuming it a second time forks the conversation.
- A session saved from a worktree gets `cd <dir> &&`: `--resume` finds the transcript by the cwd's project directory.
- Print only. Opening terminal windows is a separate explicit request.
- Non-zero exit → print its stderr line.
