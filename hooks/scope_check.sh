#!/usr/bin/env bash
# PreToolUse(Edit|Write) hook for the orchestrate-plan workflow.
# Also safe to register on PostToolUse — it detects the event and adapts — but
# PreToolUse is the one that PREVENTS the write. PostToolUse runs after the file
# is already on disk and can only hand the model a reason to undo it.
#
# Validates that a file written by a subagent of a running orchestrator is inside
# `state.current_step_allowed_paths`, and that the subagent stays off the files
# that define the guard itself.
#
# State discovery: orchestrator state lives OUTSIDE the repo, in
# ~/.claude/orchestrate-plan/state/<md5(plan_path)>/orchestrator.json.
# The active run is the state with status == "running" whose `session_id` equals
# the payload's: subagents share their parent's session id, and a run belongs to
# the session that drives it. Repo + branch + a freshness window cannot say that:
# a parallel session on one branch got another run's lease, a run dead for under
# the window widened a live one, and the window ran on timestamps a model wrote.
#
# Behavior:
#   - Write from the main thread (no `agent_id`) → not the subject, exit 0.
#   - No running state for this session → fail open, exit 0.
#   - File under the orchestrator's state directory → deny.
#   - File outside the run's repo → exit 0, unless it is ~/.claude/hooks/** or
#     ~/.claude/settings*.json → deny. A subagent writes temp files, so a blanket
#     deny here costs a scope wall per temp file (~/.claude/rules/plan-scope.md).
#   - No lease in state → fail open, exit 0.
#   - File path matches at least one glob → allow, exit 0.
#   - File path matches none → deny via the JSON form on stdout, exit 0.
#
# The deny is `hookSpecificOutput.permissionDecision: "deny"` on stdout with
# exit 0 — NOT exit 1 and NOT exit 2. Exit 1 renders as a "hook error" notice
# and the action proceeds: this guard was advisory-only from its writing until
# 2026-08-21, when an implementer subagent reported writing outside the union
# and not being stopped. Exit 2 blocks under PreToolUse but carries no
# structured reason, so the JSON form is preferred on both events.
#
# Glob support: `**` (any path including separators), `*` (any non-separator
# chars), `?` (single non-separator char). Translated to ERE regex internally
# because bash 3.2 on macOS does not support globstar.

set -uo pipefail

if ! command -v jq >/dev/null 2>&1; then
  printf 'scope_check.sh: jq not installed, skipping scope validation\n' >&2
  exit 0
fi

# Canonicalize paths so comparisons work across symlinks
# (notably macOS /tmp → /private/tmp). Falls back to as-is if no resolver.
canonicalize() {
  local p="$1"
  if command -v python3 >/dev/null 2>&1; then
    python3 -c "import os,sys; print(os.path.realpath(sys.argv[1]))" "$p" 2>/dev/null || printf '%s' "$p"
  elif command -v realpath >/dev/null 2>&1; then
    realpath "$p" 2>/dev/null || printf '%s' "$p"
  else
    printf '%s' "$p"
  fi
}

input="$(cat)"

deny() {
  local reason="$1" event
  # Emit the structured deny form on stdout with exit 0. Under PreToolUse
  # `permissionDecision: deny` prevents the write; under PostToolUse the write
  # already happened, so the reason is handed to the model as context to undo it.
  event="$(printf '%s' "$input" | jq -r '.hook_event_name // "PreToolUse"' 2>/dev/null || printf 'PreToolUse')"

  if [[ "$event" == "PostToolUse" ]]; then
    jq -n --arg r "$reason" '{hookSpecificOutput:{hookEventName:"PostToolUse", additionalContext:$r}}'
  else
    jq -n --arg r "$reason" '{hookSpecificOutput:{hookEventName:"PreToolUse", permissionDecision:"deny", permissionDecisionReason:$r}}'
  fi

  printf '%s\n' "$reason" >&2
  exit 0
}

# `agent_id` is set only when the hook fires inside a subagent — Claude Code
# builds the common payload from the agent context, and the main loop leaves it
# undefined, so the key drops out of the JSON entirely. `current_step_allowed_paths`
# is a lease on one dispatch, not a repo-wide lock, and the orchestrator writes the
# plan file (Progress Log, Session Map) and `.specify/feature.json` from the main
# thread between dispatches. Judged against the lease, those writes are denied and
# the orchestrator cannot record its own progress.
agent_id="$(printf '%s' "$input" | jq -r '.agent_id // empty' 2>/dev/null || true)"
[[ -z "$agent_id" ]] && exit 0

session_id="$(printf '%s' "$input" | jq -r '.session_id // empty' 2>/dev/null || true)"
[[ -z "$session_id" ]] && exit 0

file_path="$(printf '%s' "$input" | jq -r '.tool_input.file_path // empty' 2>/dev/null || true)"
[[ -z "$file_path" ]] && exit 0

state_root="$HOME/.claude/orchestrate-plan/state"
[[ -d "$state_root" ]] || exit 0

matched_states=()
for f in "$state_root"/*/orchestrator.json; do
  [[ -f "$f" ]] || continue
  [[ "$(jq -r '.status // empty' "$f" 2>/dev/null || true)" == "running" ]] || continue
  [[ "$(jq -r '.session_id // empty' "$f" 2>/dev/null || true)" == "$session_id" ]] || continue
  matched_states+=("$f")
done

[[ ${#matched_states[@]} -eq 0 ]] && exit 0

file_path_canon="$(canonicalize "$file_path")"
claude_canon="$(canonicalize "$HOME/.claude")"

# A wrong-case path is the same file on a case-insensitive volume, and realpath
# keeps the case it was given: unhandled, `repo/docs/x.md` reads as outside `Repo`
# and `SRC/x.php` as outside `src/**`.
case_insensitive() {
  local flipped
  flipped="$(printf '%s' "$1" | tr 'a-zA-Z' 'A-Za-z')"
  [[ "$flipped" -ef "$1" ]]
}

repo_root_canon=""
inside_repo=0
while IFS= read -r s_root; do
  [[ -z "$s_root" ]] && continue
  s_root="$(canonicalize "$s_root")"
  case_insensitive "$s_root" && shopt -s nocasematch
  if [[ "$file_path_canon" == "$s_root"/* ]]; then
    repo_root_canon="$s_root"
    inside_repo=1
    break
  fi
done < <(jq -r '.repo_root // empty' "${matched_states[@]}" 2>/dev/null)

if [[ "$file_path_canon" == "$claude_canon/orchestrate-plan/state/"* ]]; then
  deny "scope_check.sh: SCOPE_VIOLATION — ${file_path_canon} is orchestrator state. A subagent never writes it. Return a BLOCKED: SCOPE_VIOLATION envelope."
fi

if [[ "$inside_repo" == 0 ]]; then
  case "$file_path_canon" in
    "$claude_canon"/hooks/*|"$claude_canon"/settings*.json)
      deny "scope_check.sh: SCOPE_VIOLATION — ${file_path_canon} configures the hooks guarding this run. Return a BLOCKED: SCOPE_VIOLATION envelope."
      ;;
  esac
  exit 0
fi

# Union of allowed paths across the session's running states. A bare string is a
# one-item lease: left as a string it fails `add`, and the failure read as "no lease".
allowed_json="$(jq -c -s '[.[].current_step_allowed_paths // [] | if type == "array" then . else [.] end] | add' "${matched_states[@]}" 2>/dev/null || echo '[]')"

if [[ "$allowed_json" == "[]" || "$allowed_json" == "null" ]]; then
  exit 0
fi

# By length: `${var#prefix}` ignores nocasematch.
rel_path="${file_path_canon:$((${#repo_root_canon} + 1))}"

# Translate a glob pattern to an extended regex anchored at both ends.
# - `**/` → `(.*/)?` (zero or more directory segments — see below)
# - `**`  → `.*` (any chars including /)
# - `*`   → `[^/]*`
# - `?`   → `[^/]`
# - all other regex metachars are escaped
#
# `**/` has to match the empty string, or the leading directory becomes mandatory
# and the pattern stops describing what its author meant. Translated as `.*/`, the
# everything-lease `**/*` compiles to `^.*/[^/]*$`, which requires a slash and so
# excludes every file at the repo root — `playwright.config.ts`, `package.json`,
# `astro.config.mjs`. An orchestrator run leasing `["**/*"]` then denies writes to
# exactly the files a config change needs, and the agent reads it as scope it was
# not granted rather than as a defect here. Same bug, quieter: `docs/**/*.md`
# missed `docs/a.md` and matched only nested ones.
glob_to_regex() {
  local glob="$1" out="" i ch next
  local len=${#glob}
  for (( i=0; i<len; i++ )); do
    ch="${glob:$i:1}"
    case "$ch" in
      '*')
        next="${glob:$((i+1)):1}"
        if [[ "$next" == "*" ]]; then
          if [[ "${glob:$((i+2)):1}" == "/" ]]; then
            out+='(.*/)?'
            i=$((i+2))
          else
            out+=".*"
            i=$((i+1))
          fi
        else
          out+='[^/]*'
        fi
        ;;
      '?')
        out+='[^/]'
        ;;
      '.'|'+'|'('|')'|'['|']'|'{'|'}'|'^'|'$'|'|'|'\\')
        out+="\\$ch"
        ;;
      *)
        out+="$ch"
        ;;
    esac
  done
  printf '^%s$' "$out"
}

while IFS= read -r glob; do
  [[ -z "$glob" ]] && continue
  regex="$(glob_to_regex "$glob")"
  if [[ "$rel_path" =~ $regex ]]; then
    exit 0
  fi
done < <(printf '%s' "$allowed_json" | jq -r '.[]')

deny "scope_check.sh: SCOPE_VIOLATION — ${rel_path} is outside the lease ${allowed_json}. Return a BLOCKED: SCOPE_VIOLATION envelope naming the path you need. Do not retry with a different path to skirt the check, and do not write it through Bash — that only hides the write from this hook."
