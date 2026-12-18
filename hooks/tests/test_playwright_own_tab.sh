#!/usr/bin/env bash
# Table test for hooks/playwright_own_tab.sh: `bash hooks/tests/test_playwright_own_tab.sh`.

set -uo pipefail

hook="$(cd "$(dirname "$0")/.." && pwd)/playwright_own_tab.sh"
PLAYWRIGHT_TAB_STATE_DIR="$(mktemp -d)"
export PLAYWRIGHT_TAB_STATE_DIR
trap 'rm -rf "$PLAYWRIGHT_TAB_STATE_DIR"' EXIT
pass=0
fail=0

# check <label> <expected: deny|allow> <session> <agent|-> <tool> [action]
check() {
  local payload out got
  payload="$(jq -n --arg s "$3" --arg a "$4" --arg t "mcp__playwright__$5" --arg act "${6:-}" \
    '{session_id:$s, tool_name:$t, tool_input:(if $act == "" then {} else {action:$act} end)}
     + (if $a == "-" then {} else {agent_id:$a} end)')"
  out="$(printf '%s' "$payload" | "$hook" 2>/dev/null)"
  if [[ "$out" == *'"permissionDecision": "deny"'* ]]; then got=deny; elif [[ -z "$out" ]]; then got=allow; else got="other: $out"; fi
  if [[ "$got" == "$2" ]]; then pass=$((pass + 1)); else fail=$((fail + 1)); printf 'FAIL [%s] expected %s, got %s\n' "$1" "$2" "$got"; fi
}

check 'first navigate'              deny  s1 - browser_navigate
check 'list before own tab'         allow s1 - browser_tabs list
check 'snapshot before own tab'     deny  s1 - browser_snapshot
check 'open own tab'                allow s1 - browser_tabs new
check 'navigate after own tab'      allow s1 - browser_navigate
check 'other session not covered'   deny  s2 - browser_navigate
check 'subagent not covered'        deny  s1 a1 browser_click
check 'subagent opens own tab'      allow s1 a1 browser_tabs new
check 'subagent works'              allow s1 a1 browser_click
check 'select within own tabs'      allow s1 - browser_tabs select
check 'browser_close always denied' deny  s1 - browser_close
check 'close own tab'               allow s1 - browser_tabs close
check 'after close needs new tab'   deny  s1 - browser_snapshot
check 'subagent stamp kept'         allow s1 a1 browser_snapshot

# Idle window: a stamp older than the window no longer counts.
check 'reopen'                      allow s3 - browser_tabs new
printf '%s' "$(( $(date +%s) - 1300 ))" > "$PLAYWRIGHT_TAB_STATE_DIR/s3"
check 'stale stamp after idle'      deny  s3 - browser_navigate

# No session id → fail open.
out="$(printf '{"tool_name":"mcp__playwright__browser_navigate"}' | "$hook")"
if [[ -z "$out" ]]; then pass=$((pass + 1)); else fail=$((fail + 1)); echo 'FAIL [no session id] expected allow'; fi

printf '%d passed, %d failed\n' "$pass" "$fail"
(( fail == 0 ))
