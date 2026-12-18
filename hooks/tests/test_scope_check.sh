#!/usr/bin/env bash
# Table test for hooks/scope_check.sh in a throwaway HOME:
# `bash hooks/tests/test_scope_check.sh`.

set -uo pipefail

hook="$(cd "$(dirname "$0")/.." && pwd)/scope_check.sh"
sandbox="$(cd "$(mktemp -d)" && pwd -P)"
trap 'rm -rf "$sandbox"' EXIT

home="$sandbox/home"
repo="$sandbox/Repo"
state="$home/.claude/orchestrate-plan/state"
mkdir -p "$state/live" "$repo/src" "$repo/docs" "$home/.claude/hooks"

pass=0
fail=0

# write_state <dir> <session> <status> <lease as JSON>
write_state() {
  mkdir -p "$state/$1"
  jq -n --arg s "$2" --arg st "$3" --arg r "$repo" --argjson l "$4" \
    '{session_id:$s, status:$st, repo_root:$r, branch:"main", current_step_allowed_paths:$l}' \
    > "$state/$1/orchestrator.json"
}

# check <expected: deny|allow> <path> [session] [agent id, "-" for the main thread] [event]
check() {
  local path="$2" session="${3:-S1}" agent="${4:-a1}" event="${5:-PreToolUse}" payload out code got
  payload="$(jq -n --arg p "$path" --arg s "$session" --arg a "$agent" --arg e "$event" \
    '{tool_input:{file_path:$p}, session_id:$s, hook_event_name:$e} + (if $a == "-" then {} else {agent_id:$a} end)')"
  # A hook keeps working from any cwd: the repo comes from state.
  out="$(cd / && printf '%s' "$payload" | HOME="$home" "$hook" 2>/dev/null)"
  code=$?
  if [[ "$code" == 0 && "$out" == *'"permissionDecision": "deny"'* ]]; then
    got=deny
  elif [[ "$code" == 0 && "$out" == *'additionalContext'* ]]; then
    got=deny
  elif [[ "$code" == 0 && -z "$out" ]]; then
    got=allow
  else
    got="exit=$code"
  fi
  if [[ "$1" == "$got" ]]; then
    pass=$((pass + 1))
  else
    fail=$((fail + 1))
    printf 'FAIL expected %s, got %s: %s (session %s, agent %s)\n' "$1" "$got" "$path" "$session" "$agent"
  fi
}

write_state live S1 running '["src/**"]'

# The lease.
check allow "$repo/src/a.php"
check allow "$repo/src/deep/b.php"
check deny "$repo/docs/a.md"
check deny "$repo/README.md"
check deny "$repo/src/../docs/a.md"
check deny "$repo/docs/a.md" S1 a1 PostToolUse

# Who is judged.
check allow "$repo/docs/a.md" S1 -
check allow "$repo/docs/a.md" S2

# Files that define the guard.
check deny "$state/live/orchestrator.json"
check deny "$home/.claude/hooks/scope_check.sh"
check deny "$home/.claude/settings.json"
check deny "$home/.claude/settings.local.json"
check allow "$state/live/orchestrator.json" S1 -
check allow "$home/.claude/hooks/scope_check.sh" S2

# Everything else outside the repo stays free.
check allow "$sandbox/scratch/out.txt"
check allow "$home/.claude/projects/x/memory/note.md"

# A symlink out of the repo is judged where it lands.
ln -s "$home/.claude/hooks" "$repo/lnk"
check deny "$repo/lnk/evil.sh"
rm "$repo/lnk"

# Glob semantics the lease relies on.
write_state live S1 running '["**/*"]'
check allow "$repo/package.json"
check allow "$repo/docs/a.md"
write_state live S1 running '["docs/**/*.md", "CLAUDE.md"]'
check allow "$repo/docs/a.md"
check allow "$repo/docs/x/a.md"
check allow "$repo/CLAUDE.md"
check deny "$repo/docs/CLAUDE.txt"
check deny "$repo/src/CLAUDE.md"

# No lease: nothing to judge inside the repo, the guard files stay closed.
write_state live S1 running null
check allow "$repo/docs/a.md"
check deny "$state/live/orchestrator.json"
write_state live S1 running '[]'
check allow "$repo/docs/a.md"

# A bare string is a one-item lease, not "no lease".
write_state live S1 running '"docs/**"'
check allow "$repo/docs/a.md"
check deny "$repo/src/a.php"

# Other runs never touch this session's lease.
write_state live S1 running '["src/**"]'
write_state dead S9 running '["**/*"]'
check deny "$repo/docs/a.md"
rm -rf "$state/dead"

# A finished run guards nothing, a state without session_id is invisible.
write_state live S1 done '["src/**"]'
check allow "$repo/docs/a.md"
write_state live S1 running '["src/**"]'
jq 'del(.session_id)' "$state/live/orchestrator.json" > "$state/live/o" && mv "$state/live/o" "$state/live/orchestrator.json"
check allow "$repo/docs/a.md"

# A malformed state is skipped, the valid one is still enforced.
write_state live S1 running '["src/**"]'
mkdir -p "$state/broken" && printf '{not json' > "$state/broken/orchestrator.json"
check deny "$repo/docs/a.md"
rm -rf "$state/broken"

# Case-insensitive volume: a wrong-case path is the same file.
flipped="$(printf '%s' "$repo" | tr 'a-zA-Z' 'A-Za-z')"
if [[ "$flipped" -ef "$repo" ]]; then
  lower="$(printf '%s' "$sandbox" )/repo"
  check deny "$lower/docs/x.md"
  check allow "$repo/SRC/x.php"
else
  printf 'skip: volume is case-sensitive\n'
fi

printf '%d passed, %d failed\n' "$pass" "$fail"
[[ "$fail" == 0 ]]
