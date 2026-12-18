#!/usr/bin/env bash
# Status line: ccstatusline renders it, then the usage snapshot hooks/usage.py reads is written.
# stdout and the exit code are ccstatusline's own, byte for byte; the snapshot keeps an allow-list of
# fields (no paths, no account identity) and any failure writing it is swallowed.
# Overrides, read by hooks/tests/test_usage.sh: USAGE_STATUSLINE_INNER (the renderer), USAGE_DIR.

# The sentinel keeps trailing newlines that $(...) would strip from the payload.
input="$(cat; printf x)"
input="${input%x}"

if [[ -n "${USAGE_STATUSLINE_INNER:-}" ]]; then
  printf '%s' "$input" | "$USAGE_STATUSLINE_INNER"
else
  # Global install (npm i -g ccstatusline): npx spawned npm + a registry check on every refresh.
  printf '%s' "$input" | ccstatusline
fi
rc=$?

record() {
  local dir="${USAGE_DIR:-$HOME/.claude/usage}" sid snap tmp
  {
    IFS= read -r sid
    IFS= read -r snap
  } < <(printf '%s' "$input" | jq -r '
    def num: if type == "number" then . elif type == "string" then (tonumber? // null) else null end;
    (.context_window // {}) as $cw
    | ($cw.current_usage) as $cu
    | (if ($cu | type) == "number" then $cu
       elif ($cu | type) == "object" then
         ($cu.input_tokens | num // 0) + ($cu.cache_creation_input_tokens | num // 0) + ($cu.cache_read_input_tokens | num // 0)
       else null end) as $tokens
    | ($cw.context_window_size | num) as $window
    | ($cw.used_percentage | num) as $used
    | (.session_id // "" | tostring),
      ({session_id, observed_at: (now | todate),
        context: {tokens: $tokens, window: $window,
          used_pct: (if $window == null or $window <= 0 then null
                     elif $used != null then $used
                     elif $tokens != null then $tokens * 100 / $window
                     else null end)},
        effort: (.effort.level // null),
        model: (if (.model | type) == "object" then (.model.id // null) elif (.model | type) == "string" then .model else null end),
        rate_limits: (if (.rate_limits | type) == "object" then
          .rate_limits | with_entries(select((.key | test("^(five_hour|seven_day.*)$")) and (.value | type) == "object")
                                      | .value |= {pct: (.used_percentage | num), resets_at: (.resets_at | num)})
          else null end)} | tojson)')
  [[ "$sid" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ && -n "$snap" ]] || return 0
  [[ -d "$dir/sessions" ]] || mkdir -p "$dir/sessions" || return 0
  tmp="$dir/sessions/.$sid.$$"
  printf '%s\n' "$snap" > "$tmp" && mv -f "$tmp" "$dir/sessions/$sid.json" || { rm -f "$tmp"; return 0; }
  # Snapshots and delivered marks of sessions gone for a week leave with the next write.
  find "$dir/sessions" "$dir/delivered" -type f -mtime +7 -delete
}
record > /dev/null 2>&1

exit "$rc"
