#!/usr/bin/env bash
# Table test for hooks/usage.py, hooks/usage_line.py and statusline-command.sh: `bash hooks/tests/test_usage.sh`.
# The whole table runs twice — python3 from PATH and /usr/bin/python3 (ADR-012) — each hook in its settings.json form.

set -uo pipefail

hooks="$(cd "$(dirname "$0")/.." && pwd)"
root="$(dirname "$hooks")"
usage="$hooks/usage.py"
line_hook="$hooks/usage_line.py"
wrapper="$root/statusline-command.sh"
tmp="$(mktemp -d)"
trap 'chmod -R u+w "$tmp" 2>/dev/null; rm -rf "$tmp"' EXIT
pass=0
fail=0

# report <name> <why, empty on success> <what was observed>
report() {
  if [[ -z "$2" ]]; then
    pass=$((pass + 1))
  else
    fail=$((fail + 1))
    printf 'FAIL [%s] %s: %s\n  got: %s\n' "$pyname" "$1" "$2" "$3"
  fi
}

mkdir -p "$tmp/bin"
cat > "$tmp/bin/cswap" <<'EOF'
#!/bin/bash
printf '%s\n' "$*" >> "$FAKE_CSWAP_DIR/calls.log"
[[ -n "${FAKE_CSWAP_SLEEP:-}" ]] && sleep "$FAKE_CSWAP_SLEEP"
case "$1 $2" in
  "list --json") cat "$FAKE_CSWAP_DIR/list.json" ;;
  "config list") cat "$FAKE_CSWAP_DIR/config.json" ;;
  *) exit 64 ;;
esac
EOF
# Stands in for ccstatusline: its output depends on every byte of stdin, so a changed payload shows.
cat > "$tmp/bin/ccstatusline" <<'EOF'
#!/bin/bash
h="$(shasum -a 256 | cut -c1-16)"
printf '\033[36m%s\033[0m | ctx\n\n' "$h"
[[ -n "${FAKE_INNER_ERR:-}" ]] && printf 'boom\n' >&2
exit "${FAKE_INNER_RC:-0}"
EOF
printf '#!/bin/bash\necho "not json"\n' > "$tmp/bin/cswap-garbage"
chmod +x "$tmp/bin/"*

export USAGE_CSWAP_BIN="$tmp/bin/cswap"
export USAGE_STATUSLINE_INNER="$tmp/bin/ccstatusline"
export USAGE_THRESHOLDS="$hooks/usage-thresholds.json"
export USAGE_SETTINGS="$tmp/settings.json"
export FAKE_CSWAP_DIR="$tmp/cs"
mkdir -p "$FAKE_CSWAP_DIR"

# acct <number> <5h pct> <7d pct> [jq edit of the row] — one `cswap list --json` row, identity included.
acct() {
  jq -cn --argjson n "$1" --argjson f "$2" --argjson s "$3" --arg r "$FUTURE" '{
    number: $n, email: "person\($n)@example.com", organizationName: "Example Org",
    organizationUuid: "org-uuid-\($n)", isOrganization: true, active: ($n == 1),
    usageStatus: "ok", usageAgeSeconds: 30,
    usage: {fiveHour: {pct: $f, resetsAt: $r}, sevenDay: {pct: $s, resetsAt: $r}}}' | jq -c "${4:-.}"
}
pool() { jq -s '{schemaVersion: 1, activeAccountNumber: 1, accounts: .}' > "$FAKE_CSWAP_DIR/list.json"; }
# config <autoswitch.threshold> <autoswitch.weeklyThreshold or null>
config() {
  jq -n --argjson t "$1" --argjson w "$2" '{schemaVersion: 1, path: "/Users/x/.claude-swap/settings.json", settings: [
    {key: "autoswitch.threshold", value: $t, isSet: true},
    {key: "autoswitch.weeklyThreshold", value: $w, isSet: ($w != null)}]}' > "$FAKE_CSWAP_DIR/config.json"
}

# quota <name> <jq predicate over the JSON answer> [quota args…]
quota() {
  local name="$1" pred="$2" out code why=""
  shift 2
  out="$("$py" -I "$usage" quota --json "$@" 2>&1)"
  code=$?
  [[ "$code" == 0 ]] || why="exit $code"
  printf '%s' "$out" | jq -e "$pred" >/dev/null 2>&1 || why="${why:+$why; }not ($pred)"
  report "$name" "$why" "$out"
}

# exit_code <name> <expected> <usage.py args…>
exit_code() {
  local name="$1" want="$2" out code
  shift 2
  out="$("$py" -I "$usage" "$@" 2>&1)"
  code=$?
  [[ "$code" == "$want" ]] && report "$name" "" "" || report "$name" "exit $code, want $want" "$out"
}

# snap <session> <tokens|null> <window|null> <rate_limits JSON|null> [effort JSON] [age seconds] [used_pct] — a snapshot as the
# wrapper writes it; used_pct defaults to tokens/window, a whole percent of a smaller window stands for Claude Code's.
snap() {
  local observed
  observed="$("$py" -c 'import datetime,sys
t = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=int(sys.argv[1]))
print(t.strftime("%Y-%m-%dT%H:%M:%SZ"))' "${6:-0}")"
  mkdir -p "$USAGE_DIR/sessions"
  jq -n --arg sid "$1" --argjson t "$2" --argjson w "$3" --argjson rl "$4" --argjson e "${5:-\"xhigh\"}" --arg o "$observed" \
    --argjson u "${7:-null}" '{
    session_id: $sid, observed_at: $o,
    context: {tokens: $t, window: $w, used_pct: (if $u != null then $u elif $t != null and $w != null then $t * 100 / $w else null end)},
    effort: $e, model: "claude-opus-5-5", rate_limits: $rl}' > "$USAGE_DIR/sessions/$1.json"
}

# prompt <name> <session> <empty | substrings the model line must hold…> — runs the UserPromptSubmit hook.
prompt() {
  local name="$1" sid="$2" out code why="" ctx event needle
  shift 2
  out="$(printf '{"session_id":"%s","hook_event_name":"UserPromptSubmit","prompt":"x"}' "$sid" \
    | "$py" -I "$line_hook" 2>"$tmp/hook.err")"
  code=$?
  [[ "$code" == 0 ]] || why="exit $code"
  [[ -s "$tmp/hook.err" ]] && why="${why:+$why; }stderr $(head -c 200 "$tmp/hook.err")"
  # An empty stdout is also what a swallowed failure prints; the error log tells the two apart.
  [[ -s "$USAGE_DIR/hook-errors.log" ]] && why="${why:+$why; }hook-errors.log: $(tail -1 "$USAGE_DIR/hook-errors.log")"
  if [[ "$1" == empty ]]; then
    [[ -z "$out" ]] || why="${why:+$why; }stdout not empty"
  else
    event="$(printf '%s' "$out" | jq -r '.hookSpecificOutput.hookEventName // empty' 2>/dev/null)"
    ctx="$(printf '%s' "$out" | jq -r '.hookSpecificOutput.additionalContext // empty' 2>/dev/null)"
    [[ "$event" == UserPromptSubmit ]] || why="${why:+$why; }hookEventName '$event'"
    for needle in "$@"; do
      if [[ "$needle" == '!'* ]]; then
        [[ "$ctx" != *"${needle#!}"* ]] || why="${why:+$why; }holds '${needle#!}'"
      else
        [[ "$ctx" == *"$needle"* ]] || why="${why:+$why; }lacks '$needle'"
      fi
    done
  fi
  last_out="$out"
  report "$name" "$why" "$out"
}

# marks <name> <session> <jq predicate over delivered/<session>.json>
marks() {
  local f="$USAGE_DIR/delivered/$2.json"
  jq -e "$3" "$f" >/dev/null 2>&1 && report "$1" "" "" || report "$1" "not ($3)" "$(cat "$f" 2>&1)"
}

# cswap_calls <name> <expected count> — `cswap` invocations since the last reset of calls.log.
cswap_calls() {
  local n
  n="$(wc -l < "$FAKE_CSWAP_DIR/calls.log" 2>/dev/null | tr -d ' ')"
  [[ "${n:-0}" == "$2" ]] && report "$1" "" "" || report "$1" "cswap called ${n:-0} times, want $2" ""
  : > "$FAKE_CSWAP_DIR/calls.log"
}

# rl <5h pct> <7d pct> — rate_limits of a subscription session.
rl() { jq -cn --argjson f "$1" --argjson s "$2" --argjson r "$FUTURE_EPOCH" '{five_hour: {pct: $f, resets_at: $r}, seven_day: {pct: $s, resets_at: $r}}'; }

suite() {
  USAGE_DIR="$tmp/u-$pyname"
  export USAGE_DIR
  FUTURE="$("$py" -c 'import datetime
print((datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=2)).isoformat())')"
  PAST="$("$py" -c 'import datetime
print((datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=5)).isoformat())')"
  FUTURE_EPOCH="$("$py" -c 'import time; print(int(time.time()) + 7200)')"
  printf '{"effortLevel": "xhigh"}' > "$USAGE_SETTINGS"

  # Pool decision over `cswap list --json` and `cswap config list --json`.
  config 98 null
  { acct 1 99 10; acct 2 98 10; acct 3 100 10; } | pool
  quota "all known and exhausted by 5h" '.stop == true and .unknown == false and (.nearest_reset | type) == "string"'
  quota "accounts listed by number" '[.accounts[].number] == [1, 2, 3] and .accounts[0].active == true'

  { acct 1 99 10; acct 2 98 10; acct 3 50 10; } | pool
  quota "one account with headroom" '.stop == false and .unknown == false'

  { acct 1 99 10; acct 2 98 10; acct 3 0 0 '.usageStatus = "unavailable" | .usage = null'; } | pool
  quota "known exhausted, one unknown" '.stop == false and .unknown == true and .accounts[2].exhausted == null'

  { acct 1 99 10; acct 2 99 10; acct 3 10 10 '.disabled = true'; } | pool
  quota "disabled account is no reserve" '.stop == true and .accounts[2].disabled == true'

  { acct 1 99 10; acct 2 10 10 '.disabled = "yes"'; } | pool
  quota "disabled flag not a bool" '.stop == false and .unknown == true'
  { acct 1 99 10; acct 2 10 10 '.disabled = 1'; } | pool
  quota "disabled flag 1 is not a bool" '.stop == false and .unknown == true'
  { acct 1 99 10; acct 2 10 10 '.disabled = 0'; } | pool
  quota "disabled flag 0 is not a bool" '.stop == false and .unknown == true'

  { acct 1 99 10; acct 2 10 10; } | jq -s '{schemaVersion: 2, accounts: .}' > "$FAKE_CSWAP_DIR/list.json"
  quota "unknown cswap schema" '.stop == false and .unknown == true'

  { acct 1 99 10; acct 2 99 10; acct 3 10 10 '.usageAgeSeconds = 900'; } | pool
  quota "observation older than 600 s" '.stop == false and .unknown == true and .accounts[2].exhausted == null'

  { acct 1 99 10 '.usageAgeSeconds = 1300'; acct 2 10 99 '.usageAgeSeconds = 1300'; } | pool
  quota "stale exhaustion holds until resetsAt" '.stop == true and .accounts[0].age_seconds == 1300'
  { acct 1 99 10 '.usageAgeSeconds = 1300 | del(.usage.fiveHour.resetsAt)'; acct 2 99 10; } | pool
  quota "stale exhaustion without resetsAt is unknown" '.stop == false and .unknown == true and .accounts[0].exhausted == null'

  { acct 1 99 10; acct 2 99 10; acct 3 10 10 ".usage.fiveHour.resetsAt = \"$PAST\""; } | pool
  quota "resetsAt in the past" '.stop == false and .unknown == true and .accounts[2].exhausted == null'

  { acct 1 99 10; acct 2 10 99 ".usage.fiveHour.resetsAt = \"$PAST\""; } | pool
  quota "a fresh exhausted window outweighs a stale one" '.stop == true and .accounts[1].exhausted == true'

  config 98 95
  { acct 1 10 96; acct 2 10 97; acct 3 99 10; } | pool
  quota "7d at weeklyThreshold" '.stop == true and .accounts[0].weekly_threshold == 95'
  config 98 null
  quota "7d below threshold while weeklyThreshold unset" '.stop == false and .accounts[0].weekly_threshold == 98'

  { acct 1 10 10 ".usage.scoped = [{name: \"Fable\", pct: 99.0, resetsAt: \"$FUTURE\"}]"
    acct 2 10 10 ".usage.scoped = [{name: \"Fable\", pct: 99.0, resetsAt: \"$FUTURE\"}]"; } | pool
  quota "scoped Fable bucket counts for a Fable model" '.stop == true' --model claude-fable-5-1
  quota "scoped Fable bucket ignored for opus" '.stop == false' --model opus
  quota "scoped bucket shown, not counted without --model" '.stop == false and .accounts[0].scoped[0].name == "Fable"'

  { acct 1 99 10; acct 2 60 10 '.threshold = 50.0'; } | pool
  quota "per-account cswap threshold" '.stop == true and .accounts[1].switch_threshold == 50'

  { acct 1 99 10; acct 2 98 10; acct 3 50 10; } | pool
  quota "no email, organization or settings path in the output" \
    '[.. | objects | keys[]] | map(test("email|organization|path"; "i")) | any | not'
  out="$("$py" -I "$usage" quota --json 2>&1)"
  [[ "$out" != *example* && "$out" != *org-uuid* && "$out" != */Users/* ]] && report "no identity strings" "" "" \
    || report "no identity strings" "identity leaked" "$out"
  out="$("$py" -I "$usage" quota 2>&1)"
  [[ "$?" == 0 && "$out" == *"account 3"* ]] && report "plain quota output" "" "" || report "plain quota output" "no account line" "$out"

  USAGE_CSWAP_BIN="$tmp/bin/nope" quota "cswap missing" '.stop == false and .unknown == true and (.why | type) == "string"'
  USAGE_CSWAP_BIN="$tmp/bin/cswap-garbage" quota "cswap prints garbage" '.stop == false and .unknown == true'

  exit_code "unknown flag" 2 quota --bogus
  exit_code "context without --session" 2 context
  exit_code "session id with a path" 2 context --session ../evil
  exit_code "no subcommand" 2

  # context CLI.
  snap c1 412000 1000000 null
  out="$("$py" -I "$usage" context --session c1 --json 2>&1)"
  printf '%s' "$out" | jq -e '.known == true and .tokens == 412000 and .window == 1000000 and .used_pct == 41.2 and .pct_window == 1000000 and .age_seconds < 60' >/dev/null 2>&1 \
    && report "context known" "" "" || report "context known" "fields" "$out"
  # The numbers of 2026-12-05: 306 691 tokens read as 77% on the 400k `auto` window of a 1M model.
  snap c4 306691 1000000 null '"xhigh"' 0 77
  out="$("$py" -I "$usage" context --session c4 --json 2>&1)"
  printf '%s' "$out" | jq -e '.used_pct == 77 and .window == 1000000 and .pct_window == 398300' >/dev/null 2>&1 \
    && report "context: percent of the auto-compact window" "" "" || report "context: percent of the auto-compact window" "fields" "$out"
  out="$("$py" -I "$usage" context --session c4 2>&1)"
  [[ "$out" == "context: 77% of the ~398k auto-compact window (307k tokens; model window 1000k), observed "* ]] \
    && report "context text names the auto-compact window" "" "" || report "context text names the auto-compact window" "text" "$out"
  # A whole percent of the model window stays the model window even where rounding moves it most.
  snap c5 119117 1000000 null '"xhigh"' 0 12
  out="$("$py" -I "$usage" context --session c5 --json 2>&1)"
  printf '%s' "$out" | jq -e '.pct_window == 1000000' >/dev/null 2>&1 \
    && report "context: rounded percent of the model window" "" "" || report "context: rounded percent of the model window" "fields" "$out"
  snap c6 4000 1000000 null '"xhigh"' 0 0
  out="$("$py" -I "$usage" context --session c6 --json 2>&1)"
  printf '%s' "$out" | jq -e '.used_pct == 0 and .pct_window == 1000000' >/dev/null 2>&1 \
    && report "context: zero percent implies no window" "" "" || report "context: zero percent implies no window" "fields" "$out"
  snap c2 412000 1000000 null '"xhigh"' 900
  out="$("$py" -I "$usage" context --session c2 --json 2>&1)"
  printf '%s' "$out" | jq -e '.known == false and (.why | type) == "string"' >/dev/null 2>&1 \
    && report "context stale" "" "" || report "context stale" "fields" "$out"
  out="$("$py" -I "$usage" context --session never --json 2>&1)"
  printf '%s' "$out" | jq -e '.known == false' >/dev/null 2>&1 \
    && report "context missing" "" "" || report "context missing" "fields" "$out"
  snap c3 412000 null null
  out="$("$py" -I "$usage" context --session c3 --json 2>&1)"
  printf '%s' "$out" | jq -e '.known == true and .tokens == 412000 and .used_pct == null' >/dev/null 2>&1 \
    && report "context without window" "" "" || report "context without window" "fields" "$out"

  # Status line wrapper against a fake ccstatusline.
  local live="$tmp/live.json" bare="$tmp/bare.json" p
  jq -n --argjson r "$FUTURE_EPOCH" '{
    hook_event_name: "Status", session_id: "w1", transcript_path: "/Users/x/.claude/projects/p/w1.jsonl",
    cwd: "/Users/x/work/secret-repo", model: {id: "claude-opus-5-5", display_name: "Opus 5.5"},
    workspace: {current_dir: "/Users/x/work/secret-repo", project_dir: "/Users/x/work/secret-repo"},
    version: "2.1.240", output_style: {name: "default"}, effort: {level: "xhigh"},
    cost: {total_cost_usd: 1.5, total_duration_ms: 1000},
    context_window: {context_window_size: 1000000, total_input_tokens: 5000000, total_output_tokens: 20000,
      current_usage: {input_tokens: 2000, output_tokens: 900, cache_creation_input_tokens: 10000, cache_read_input_tokens: 400000},
      used_percentage: 41.2},
    rate_limits: {five_hour: {used_percentage: 37, resets_at: $r}, seven_day: {used_percentage: 22, resets_at: $r},
      seven_day_opus: {used_percentage: 30, resets_at: $r}, spend_limit: {used_percentage: 5, used_usd: 3, limit_usd: 60}}}' > "$live"
  printf '\n' >> "$live"
  jq 'del(.rate_limits) | .session_id = "w2"' "$live" > "$bare"
  printf '\n' >> "$bare"
  for p in "$live" "$bare"; do
    "$wrapper" < "$p" > "$tmp/wrapped.out"; local wrc=$?
    "$USAGE_STATUSLINE_INNER" < "$p" > "$tmp/direct.out"; local drc=$?
    if cmp -s "$tmp/wrapped.out" "$tmp/direct.out" && [[ "$wrc" == "$drc" ]]; then
      report "wrapper output byte for byte ($(basename "$p"))" "" ""
    else
      report "wrapper output byte for byte ($(basename "$p"))" "differs (rc $wrc vs $drc)" "$(od -c "$tmp/wrapped.out" | head -3)"
    fi
  done

  local s="$USAGE_DIR/sessions/w1.json"
  jq -e '(keys == ["context", "effort", "model", "observed_at", "rate_limits", "session_id"])
    and .context == {tokens: 412000, window: 1000000, used_pct: 41.2}
    and .effort == "xhigh" and .model == "claude-opus-5-5"
    and (.rate_limits | keys) == ["five_hour", "seven_day", "seven_day_opus"]
    and .rate_limits.five_hour.pct == 37' "$s" >/dev/null 2>&1 \
    && report "snapshot holds FR-001 fields only" "" "" || report "snapshot holds FR-001 fields only" "fields" "$(cat "$s" 2>&1)"
  grep -q '/Users\|transcript\|cwd\|secret-repo\|spend' "$s" 2>/dev/null \
    && report "snapshot without paths" "path leaked" "$(cat "$s")" || report "snapshot without paths" "" ""
  jq -e '.rate_limits == null' "$USAGE_DIR/sessions/w2.json" >/dev/null 2>&1 \
    && report "snapshot without rate_limits" "" "" || report "snapshot without rate_limits" "fields" "$(cat "$USAGE_DIR/sessions/w2.json" 2>&1)"

  FAKE_INNER_RC=3 FAKE_INNER_ERR=1 "$wrapper" < "$live" > "$tmp/wrapped.out" 2> "$tmp/wrapped.err"; local wrc=$?
  FAKE_INNER_RC=3 "$USAGE_STATUSLINE_INNER" < "$live" > "$tmp/direct.out" 2>/dev/null
  if [[ "$wrc" == 3 ]] && cmp -s "$tmp/wrapped.out" "$tmp/direct.out" && [[ "$(cat "$tmp/wrapped.err")" == boom ]]; then
    report "inner failure passes through" "" ""
  else
    report "inner failure passes through" "rc $wrc" "$(cat "$tmp/wrapped.err")"
  fi

  mkdir -p "$tmp/ro-$pyname"
  chmod 500 "$tmp/ro-$pyname"
  "$USAGE_STATUSLINE_INNER" < "$live" > "$tmp/direct.out"
  USAGE_DIR="$tmp/ro-$pyname/u" "$wrapper" < "$live" > "$tmp/wrapped.out" 2> "$tmp/wrapped.err"; wrc=$?
  if [[ "$wrc" == 0 ]] && cmp -s "$tmp/wrapped.out" "$tmp/direct.out" && [[ ! -s "$tmp/wrapped.err" ]]; then
    report "unwritable USAGE_DIR keeps the output" "" ""
  else
    report "unwritable USAGE_DIR keeps the output" "rc $wrc" "$(cat "$tmp/wrapped.err")"
  fi

  jq '.session_id = "../evil"' "$live" | "$wrapper" > /dev/null
  [[ ! -e "$USAGE_DIR/evil.json" && ! -e "$USAGE_DIR/sessions/../evil.json" ]] \
    && report "session id with a path is not written" "" "" || report "session id with a path is not written" "written" ""

  mkdir -p "$USAGE_DIR/delivered"
  printf '{}' > "$USAGE_DIR/sessions/old.json"
  printf '{}' > "$USAGE_DIR/delivered/old.json"
  printf '{}' > "$USAGE_DIR/delivered/young.json"
  touch -t "$(date -v-10d +%Y%m%d%H%M 2>/dev/null || date -d '10 days ago' +%Y%m%d%H%M)" \
    "$USAGE_DIR/sessions/old.json" "$USAGE_DIR/delivered/old.json"
  "$wrapper" < "$live" > /dev/null
  [[ ! -e "$USAGE_DIR/sessions/old.json" && ! -e "$USAGE_DIR/delivered/old.json" && -e "$USAGE_DIR/delivered/young.json" ]] \
    && report "files older than 7 days removed" "" "" || report "files older than 7 days removed" "kept" "$(ls -la "$USAGE_DIR"/*)"

  # Threshold crossings, the hook run the way settings.json runs it.
  { acct 1 37 22; acct 2 10 10; } | pool
  : > "$FAKE_CSWAP_DIR/calls.log"
  snap s1 500000 1000000 "$(rl 37 22)"
  prompt "below 60%" s1 empty
  cswap_calls "nothing to say: cswap not read" 0
  marks "below 60%: marks open" s1 '.["context.warn"] == false and .["context.close_step"] == false'
  snap s1 610000 1000000 "$(rl 37 22)"
  prompt "first crossing of 60%" s1 "context 61% (610k/1000k)" "warn" "5h 37%" "7d 22%" "account 1" "effort xhigh"
  cswap_calls "a line goes out: cswap read once" 1
  snap s1 650000 1000000 "$(rl 37 22)"
  prompt "stays above 60%" s1 empty
  marks "stays above 60%: mark held" s1 '.["context.warn"] == true and .["context.close_step"] == false'
  snap s1 400000 1000000 "$(rl 37 22)"
  prompt "drops below 60%" s1 empty
  marks "drops below 60%: mark reopened" s1 '.["context.warn"] == false'
  snap s1 620000 1000000 "$(rl 37 22)"
  prompt "crosses 60% again" s1 "context 62%"

  snap s2 300000 1000000 "$(rl 37 22)"
  prompt "fresh session at 30%" s2 empty
  snap s2 800000 1000000 "$(rl 37 22)"
  prompt "jump over 60% and 75%" s2 "context 80%" "close-step: finish the current edit, offer /commit" "!warn"
  snap s2 820000 1000000 "$(rl 37 22)"
  prompt "stays above both" s2 empty
  marks "stays above both: both marks held" s2 '.["context.warn"] == true and .["context.close_step"] == true'

  snap s3 100000 1000000 "$(rl 96 22)"
  { acct 1 96 22; acct 2 10 10; } | pool
  prompt "5h of the active account at 95%" s3 "5h 96%" "!7d 96%"
  { acct 1 96 96; acct 2 10 10; } | pool
  prompt "then 7d at 95%: own mark" s3 "7d 96%"
  prompt "both quotas stay high" s3 empty
  marks "both quota marks held" s3 '.["quota.5h.warn"] == true and .["quota.7d.warn"] == true'
  snap s3 100000 1000000 "$(rl 10 10)"
  { acct 1 10 10; acct 2 10 10; } | pool
  : > "$FAKE_CSWAP_DIR/calls.log"
  prompt "quotas reset" s3 empty
  cswap_calls "a set quota mark is re-read from cswap" 1
  marks "quota marks reopened" s3 '.["quota.5h.warn"] == false and .["quota.7d.warn"] == false'

  snap s4 610000 1000000 null
  prompt "snapshot without rate_limits" s4 "context 61%" "!5h" "!7d"
  snap s11 306691 1000000 null '"xhigh"' 0 77
  prompt "close-step on the auto-compact window" s11 "context 77% of the ~398k auto-compact window (307k tokens; model window 1000k)" \
    "close-step" "!/1000k)"
  { acct 1 96 22; acct 2 10 10; } | pool
  snap s5 412000 null "$(rl 37 22)"
  : > "$FAKE_CSWAP_DIR/calls.log"
  prompt "window unknown: context thresholds silent" s5 empty
  marks "window unknown: no context marks" s5 'has("context.warn") | not'
  snap s5 412000 null "$(rl 96 22)"
  prompt "window unknown: tokens without a percent" s5 "context 412k tokens" "!41%"
  { acct 1 37 22; acct 2 10 10; } | pool
  snap s6 800000 1000000 "$(rl 37 22)" '"xhigh"' 900
  prompt "snapshot older than 600 s" s6 empty
  [[ ! -e "$USAGE_DIR/delivered/s6.json" ]] && report "stale snapshot touches no marks" "" "" \
    || report "stale snapshot touches no marks" "marks written" "$(cat "$USAGE_DIR/delivered/s6.json")"

  printf '{ broken' > "$tmp/bad-thresholds.json"
  snap s7 610000 1000000 "$(rl 37 22)"
  USAGE_THRESHOLDS="$tmp/bad-thresholds.json" prompt "broken thresholds file names the reason" s7 "context 61%" "thresholds: defaults"

  local t0 t1
  snap s8 100000 1000000 "$(rl 96 22)"
  t0="$("$py" -c 'import time; print(time.time())')"
  FAKE_CSWAP_SLEEP=3 prompt "slow cswap: silent" s8 empty
  t1="$("$py" -c 'import time; print(time.time())')"
  "$py" -c "import sys; sys.exit(0 if $t1 - $t0 < 1.5 else 1)" && report "slow cswap under 1.5 s" "" "" \
    || report "slow cswap under 1.5 s" "took $("$py" -c "print(round($t1 - $t0, 2))") s" ""
  snap s9 800000 1000000 "$(rl 37 22)"
  FAKE_CSWAP_SLEEP=3 prompt "slow cswap with a crossing: line still delivered" s9 "close-step" "quota unknown (cswap timed out"
  marks "slow cswap: context marks set after delivery" s9 '.["context.close_step"] == true'

  # A state write slower than the whole budget: the line must already be out, and the mark saved.
  snap s10 610000 1000000 null
  out="$(printf '{"session_id":"s10"}' | "$py" -I -c '
import runpy, sys, time
sys.path.insert(0, sys.argv[1])
import usage
real = usage.save_state
usage.save_state = lambda s, st: (time.sleep(1.2), real(s, st))
runpy.run_path(sys.argv[1] + "/usage_line.py", run_name="__main__")' "$hooks" 2>&1)"; code=$?
  if [[ "$code" == 0 && "$out" == *"context 61%"* ]]; then report "slow state write: line out first" "" ""; else report "slow state write: line out first" "exit $code" "$out"; fi
  marks "slow state write: mark saved after the line" s10 '.["context.warn"] == true'

  exit_code "session id with a trailing newline" 2 context --session "$(printf 'abc\nx')"
  out="$("$py" -I "$usage" context --session "abc
" --json 2>&1)"; code=$?
  [[ "$code" == 2 ]] && report "session id ending in a newline" "" "" || report "session id ending in a newline" "exit $code" "$out"

  local bad_dir="$USAGE_DIR"
  USAGE_DIR="$tmp/u-badinput-$pyname"
  out="$(printf 'not json' | "$py" -I "$line_hook" 2>&1)"; code=$?
  if [[ "$code" == 0 && -z "$out" ]] && grep -q JSONDecodeError "$USAGE_DIR/hook-errors.log" 2>/dev/null; then
    report "hook input not JSON: silent, logged" "" ""
  else
    report "hook input not JSON: silent, logged" "exit $code" "$out $(cat "$USAGE_DIR/hook-errors.log" 2>&1)"
  fi
  USAGE_DIR="$bad_dir"

  jq '.session_id = "w9" | .context_window.used_percentage = 76 | .context_window.current_usage = 760000' "$live" | "$wrapper" > /dev/null
  prompt "wrapper snapshot feeds the hook" w9 "context 76% (760k/1000k)" "close-step"
  jq '.session_id = "w10" | .context_window.used_percentage = 77
    | .context_window.current_usage = {input_tokens: 2, output_tokens: 415, cache_creation_input_tokens: 1630, cache_read_input_tokens: 305059}' \
    "$live" | "$wrapper" > /dev/null
  prompt "wrapper snapshot on the auto-compact window" w10 "context 77% of the ~398k auto-compact window (307k tokens; model window 1000k)"

  out="$("$py" -I "$usage" line --session s1 2>&1)"; code=$?
  [[ "$code" == 0 && -z "$out" ]] && report "line CLI, no crossing" "" "" || report "line CLI, no crossing" "exit $code" "$out"

  # Effort against settings.json.
  snap e1 100000 1000000 null '"xhigh"'
  prompt "effort matches settings" e1 empty
  marks "effort checked once known" e1 '.effort_checked == true'
  snap e2 100000 1000000 null '"medium"'
  prompt "effort differs from settings" e2 "effort medium" "xhigh"
  printf '%s' "$last_out" | jq -e '.systemMessage | test("medium") and test("xhigh")' >/dev/null 2>&1 \
    && report "effort mismatch reaches the author" "" "" || report "effort mismatch reaches the author" "no systemMessage" "$last_out"
  prompt "effort reported once per session" e2 empty
  marks "effort mismatch: checked mark kept" e2 '.effort_checked == true'
  snap e3 100000 1000000 null null
  prompt "effort not yet known" e3 empty
  [[ ! -e "$USAGE_DIR/delivered/e3.json" ]] || jq -e '.effort_checked != true' "$USAGE_DIR/delivered/e3.json" >/dev/null \
    && report "unknown effort leaves the check open" "" "" || report "unknown effort leaves the check open" "checked" ""
  snap e3 100000 1000000 null '"low"'
  prompt "first known effort is compared" e3 "effort low"
  printf '{"effortLevel": "xhigh", "modelSettings": {"claude-opus-5-5": {"effortLevel": "high"}}}' > "$USAGE_SETTINGS"
  snap e4 100000 1000000 null '"high"'
  prompt "per-model effortLevel wins" e4 empty
  marks "per-model effortLevel: checked" e4 '.effort_checked == true'
  printf '{}' > "$USAGE_SETTINGS"
  snap e5 100000 1000000 null '"medium"'
  prompt "effortLevel not set: no comparison" e5 empty
}

pys=(python3)
[[ -x /usr/bin/python3 && "$(command -v python3)" != /usr/bin/python3 ]] && pys+=(/usr/bin/python3)
for py in "${pys[@]}"; do
  pyname="$("$py" -c 'import sys; print("py%d.%d" % sys.version_info[:2])')"
  suite
done

printf '%d passed, %d failed (%s)\n' "$pass" "$fail" "${pys[*]}"
[[ "$fail" == 0 ]]
