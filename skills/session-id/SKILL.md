---
name: session-id
description: "Print the CURRENT Claude Code session: its id, its title (hand-set or generated), the transcript path, the `claude --resume` command and the Spec Kit package pinned to it. Use when the user runs /session-id, or asks for the session's id, name or title, where this session's transcript lives, how to resume this session, or which session this is."
allowed-tools: Bash
---

# Session-Id Skill

Run and print its output as-is, in a code block, nothing else:

```bash
~/.claude/skills/session-id/scripts/session-id.sh
```

- The id is `CLAUDE_CODE_SESSION_ID`, exported by Claude Code into every Bash call; the same id reaches hooks as `session_id` and names the pin file of `/speckit-use`.
- The title comes from the transcript: the last `custom-title` record wins over the last `ai-title` record. No title → the script says so; do not invent one.
- Non-zero exit → print its stderr line; do not try to recover the id another way.
