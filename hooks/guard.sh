#!/usr/bin/env bash
# PreToolUse(Bash) hook, registered globally. Blocks catastrophic shell commands
# unless the command carries the explicit `# allow-destructive` marker. The same
# file on PermissionRequest(Bash) refuses for a subagent what nobody would answer.
#
# The deny is `hookSpecificOutput.permissionDecision: "deny"` on stdout with
# exit 0, the shape `scope_check.sh` documents. Exit 1 renders as a hook error
# and the command runs: this hook blocked nothing from its writing until
# 2026-11-02. Without jq there is no JSON to emit, so that path exits 2.
#
# Patterns run on the command with quoted strings, heredoc bodies and comments
# removed, because a real deny makes a text match expensive: a commit message
# or a `grep` naming `git push` is not a push. The price is that `bash -c "..."`
# and `"$(...)"` pass unread. This is a backstop, not a sandbox: anything not
# listed passes through.

set -euo pipefail

input="$(cat)"

have_jq=0
command -v jq >/dev/null 2>&1 && have_jq=1

cmd=""
agent_id=""
if [[ "$have_jq" == 1 ]]; then
  cmd="$(printf '%s' "$input" | jq -r '.tool_input.command // empty' 2>/dev/null || true)"
  agent_id="$(printf '%s' "$input" | jq -r '.agent_id // empty' 2>/dev/null || true)"
else
  # Unable to tell who is calling, so the subagent-only rule applies to everyone.
  agent_id="unknown"
fi
[[ -z "$cmd" ]] && cmd="$input"

# PermissionRequest: under bypassPermissions Claude Code still asks about a removal
# it cannot vouch for and about a command it cannot parse. The main session's prompt
# denies itself after two minutes; a background subagent's waits for a person, and
# held whole nights (8 h on 2026-12-30). Answering the prompt covers every such form,
# where a list of patterns here missed the ones with no `rm` in them. In the other
# modes a prompt is the person's to answer.
if [[ "$have_jq" == 1 ]] && [[ "$(printf '%s' "$input" | jq -r '.hook_event_name // empty' 2>/dev/null)" == "PermissionRequest" ]]; then
  if [[ -n "$agent_id" ]] && [[ "$(printf '%s' "$input" | jq -r '.permission_mode // empty' 2>/dev/null)" == "bypassPermissions" ]]; then
    # shellcheck disable=SC2016
    jq -n --arg m 'guard.sh: this command would have stopped on a permission prompt, and nobody answers one of a subagent, so it is refused. Nothing of it has run. Claude Code asks when a removal may reach more than it names, or when the shell may read the command otherwise than it was parsed. Rewrite it, do not repeat it:
- a glob or a trailing slash under a variable: "${DIR:?}"/*.json instead of $DIR/*.json, or the literal path;
- a target that is only $(...), or a bare *, or a/*/*: print the paths first, then remove them by their literal names in a command of their own;
- a variable set from $(pwd) or git rev-parse: the literal path;
- no rm in it: zsh-only expansions such as ${(f)X}, or quotes nested in $(...): use plain sh, split the command, or put the script into a file.
A removal you do not need: leave the files and name them in your report.' \
      '{hookSpecificOutput:{hookEventName:"PermissionRequest", decision:{behavior:"deny", message:$m}}}'
  fi
  exit 0
fi

if printf '%s' "$cmd" | grep -qE '#[[:space:]]*allow-destructive\b'; then
  exit 0
fi

deny() {
  local reason="guard.sh: blocked $1"$'\n'
  reason+="${2:-Add \`# allow-destructive\` on the same line if you truly mean it.}"
  if [[ "$have_jq" == 1 ]]; then
    jq -n --arg r "$reason" '{hookSpecificOutput:{hookEventName:"PreToolUse", permissionDecision:"deny", permissionDecisionReason:$r}}'
    exit 0
  fi
  printf '%s\n' "$reason" >&2
  exit 2
}

# 8. A wait loop on `pgrep -f` — the pattern is in the polling shell's own command
#    line, so it matches itself and the loop never ends (app3, 2026-08-31 → 10-30).
#    Read from the raw command: such a loop usually lives inside `bash -c '...'`.
if printf '%s' "$cmd" | grep -qE '\b(while|until)\b[^;]*\bpgrep\b[^;]*[[:space:]](-[[:alpha:]]*f|--full)\b'; then
  deny 'wait loop on `pgrep -f` (matches its own shell, never ends)' \
    "Keep the PID (\$!) and wait on it, bounded: timeout 1h bash -c 'while ps -p PID >/dev/null; do sleep 15; done'
Not \`kill -0\`: it fails with EPERM on another user's process. \`# allow-destructive\` on the line overrides."
fi

# shellcheck disable=SC2016
strip_py='
import re, sys

s = sys.stdin.read()
heredoc = re.compile(r"""<<(-?)[ \t]*(?:\x27([^\x27]+)\x27|"([^"]+)"|\\?([A-Za-z_][A-Za-z0-9_]*))""")
out, pending, i, n = [], [], 0, len(s)

while i < n:
    c = s[i]
    if c == "\\":
        out.append(s[i:i + 2])
        i += 2
    elif c == "\x27":
        j = s.find("\x27", i + 1)
        i = n if j < 0 else j + 1
    elif c == "\"":
        # `"$(cat <<EOF ... EOF)"` carries quotes of its own, so a quote closes
        # the string only outside any parentheses opened inside it.
        i, depth = i + 1, 0
        while i < n and not (s[i] == "\"" and depth == 0):
            if s[i] == "\\":
                i += 1
            elif s[i] == "(":
                depth += 1
            elif s[i] == ")":
                depth = max(0, depth - 1)
            i += 1
        i += 1
    elif c == "#" and (i == 0 or s[i - 1] in " \t\n;"):
        j = s.find("\n", i)
        i = n if j < 0 else j
    elif s.startswith("<<<", i):
        out.append("<<<")
        i += 3
    elif c == "<" and heredoc.match(s, i):
        m = heredoc.match(s, i)
        pending.append((m.group(1) == "-", m.group(2) or m.group(3) or m.group(4)))
        i = m.end()
    elif c == "\n" and pending:
        out.append(c)
        i += 1
        for tabs, word in pending:
            while i < n:
                j = s.find("\n", i)
                j = n if j < 0 else j
                line, i = s[i:j], min(j + 1, n)
                if (line.lstrip("\t") if tabs else line) == word:
                    break
        pending = []
    else:
        out.append(c)
        i += 1

sys.stdout.write("".join(out))
'

code="$cmd"
# Without jq `cmd` is the raw JSON payload, whose quotes are not shell quotes.
if [[ "$have_jq" == 1 ]] && command -v python3 >/dev/null 2>&1; then
  code="$(printf '%s' "$cmd" | python3 -c "$strip_py" 2>/dev/null)" || code="$cmd"
fi

matches() {
  printf '%s' "$code" | grep -qE "$1"
}

# `git`, then any global options: `git -C dir push`, `git --no-pager push`.
git_='\bgit([[:space:]]+(-[Cc][[:space:]]+[^[:space:]]+|--?[[:alnum:]][^[:space:]]*))*[[:space:]]+'
target='[[:space:]](/|~|\$HOME)([[:space:]]|$|;|&)'

# 1. `rm -rf /` and `rm -rf ~` (root or home wipe).
if matches '\brm[[:space:]]+(-[-[:alnum:]]+[[:space:]]+)+(/|~|\$HOME)([[:space:]]|$|;|&)'; then
  deny "destructive rm against / or ~"
fi

# 2. Force push, from any session.
if matches "${git_}push\\b[^;&|]*(--force\\b|--force-with-lease\\b|[[:space:]]-[[:alpha:]]*f[[:alpha:]]*([[:space:]]|\$))"; then
  deny "force push"
fi

# 3. Plain `git push` — subagents only: a push the author asked for runs in the
#    main session, and a marker on every such push would stop meaning anything.
if [[ -n "$agent_id" ]] && matches "${git_}push\\b"; then
  deny "git push from a subagent (push only from the main session, on request)"
fi

# 4. `git reset --hard`.
if matches "${git_}reset\\b[^;&|]*--hard\\b"; then
  deny "git reset --hard"
fi

# 5. `git clean -f` — without force it deletes nothing (`clean.requireForce`).
if matches "${git_}clean\\b[^;&|]*[[:space:]](-[[:alpha:]]*f[[:alpha:]]*|--force)\\b"; then
  deny "git clean -f"
fi

# 6. Recursive chmod/chown on / or ~ itself, not on a path ending in a slash.
if matches "\\b(chmod|chown)[[:space:]]+-R\\b[^;&|]*${target}"; then
  deny "recursive chmod/chown against / or ~"
fi

# 7. `dd` onto a block device; `of=/dev/null` is a benchmark.
if matches '\bdd\b.*of=/dev/(r?disk|sd|hd|vd|xvd|nvme|mmcblk|loop)'; then
  deny "dd to a block device"
fi

exit 0
