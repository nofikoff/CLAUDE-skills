#!/usr/bin/env bash
# PreToolUse(mcp__playwright__.*) hook: every caller works in a tab it opened itself.
#
# All sessions share one Playwright MCP server with `--shared-browser-context`
# (~/.claude/mcp/playwright/README.md). Measured on @playwright/mcp 0.0.84: the
# current tab is tracked per client, but a client that has not opened a tab lands
# on tab 0 — another session's — and a client whose current tab was closed falls
# onto a neighbour's. Either way its next navigate or click acts on someone
# else's page, and nothing reports it.
#
# Behavior, per caller (session_id, plus agent_id inside a subagent — subagents
# share their parent's session_id, and two of them on one tab is the same clash):
#   - browser_tabs list                 → allow.
#   - browser_tabs new                  → allow, stamp the caller.
#   - browser_tabs close (any index)    → allow, drop the stamp: the caller may have
#                                         just closed its own current tab.
#   - browser_close                     → deny: in a shared context it only errors.
#   - anything else, stamp fresher than the idle window → allow, refresh the stamp.
#   - anything else otherwise           → deny until browser_tabs new.
# The idle window covers what no payload shows: the author closing tabs by hand
# at the end of the day, and a server restart that resets every client's tab.
#
# Deny is the JSON decision on stdout with exit 0 (see scope_check.sh for why
# not exit 1/2). No jq or no session_id → fail open.

set -uo pipefail

command -v jq >/dev/null 2>&1 || exit 0

state_dir="${PLAYWRIGHT_TAB_STATE_DIR:-$HOME/.claude/playwright/session}"
idle_seconds="${PLAYWRIGHT_TAB_IDLE_SECONDS:-1200}"

input="$(cat)"
field() { printf '%s' "$input" | jq -r "$1 // empty" 2>/dev/null || true; }

session_id="$(field .session_id)"
[[ -z "$session_id" ]] && exit 0
agent_id="$(field .agent_id)"
tool="$(field .tool_name)"
tool="${tool#mcp__playwright__}"
action="$(field .tool_input.action)"

mkdir -p "$state_dir" 2>/dev/null || exit 0
find "$state_dir" -type f -mtime +2 -delete 2>/dev/null
stamp="$state_dir/${session_id}${agent_id:+_$agent_id}"

deny() {
  jq -n --arg r "$1" '{hookSpecificOutput:{hookEventName:"PreToolUse", permissionDecision:"deny", permissionDecisionReason:$r}}'
  exit 0
}

now="$(date +%s)"

if [[ "$tool" == "browser_tabs" ]]; then
  case "$action" in
    list) exit 0 ;;
    new) printf '%s' "$now" > "$stamp"; exit 0 ;;
    close) rm -f "$stamp"; exit 0 ;;
  esac
fi

if [[ "$tool" == "browser_close" ]]; then
  deny "playwright_own_tab.sh: the browser is shared by every session and cannot be closed. Close your own tab with browser_tabs action=close, or leave it — the author closes tabs at the end of the day."
fi

last="$(cat "$stamp" 2>/dev/null || true)"
if [[ "$last" =~ ^[0-9]+$ ]] && (( now - last < idle_seconds )); then
  printf '%s' "$now" > "$stamp"
  exit 0
fi

deny "playwright_own_tab.sh: open your own tab first — browser_tabs action=new (with url). The browser is shared by every session; without a tab of your own this call acts on another session's page. Needed on first use, after closing a tab, and after $((idle_seconds / 60)) minutes without browser calls."
