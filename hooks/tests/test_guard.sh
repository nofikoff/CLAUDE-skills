#!/usr/bin/env bash
# Table test for hooks/guard.sh: `bash hooks/tests/test_guard.sh`.
# A deny is the JSON decision on stdout with exit 0; exit 1 would let the command run.

set -uo pipefail

guard="$(cd "$(dirname "$0")/.." && pwd)/guard.sh"
pass=0
fail=0

report() {
  if [[ "$2" == "$3" ]]; then
    pass=$((pass + 1))
  else
    fail=$((fail + 1))
    printf 'FAIL [%s] expected %s, got %s\n  %s\n' "$1" "$2" "$3" "$4"
  fi
}

# check <expected: deny|allow> <caller: main|sub> <command>
check() {
  local payload out code got
  if [[ "$2" == "sub" ]]; then
    payload="$(jq -n --arg c "$3" '{tool_input:{command:$c}, agent_id:"a123"}')"
  else
    payload="$(jq -n --arg c "$3" '{tool_input:{command:$c}}')"
  fi
  out="$(printf '%s' "$payload" | "$guard" 2>/dev/null)"
  code=$?
  if [[ "$code" == 0 && "$out" == *'"permissionDecision": "deny"'* ]]; then
    got=deny
  elif [[ "$code" == 0 && -z "$out" ]]; then
    got=allow
  else
    got="exit=$code"
  fi
  report "$2" "$1" "$got" "$3"
}

# Catastrophic forms are denied everywhere.
check deny main 'rm -rf /'
check deny main 'rm -rf ~'
check deny main 'rm -rf $HOME'
check deny main 'rm -rf --no-preserve-root /'
check deny main 'cd /tmp && rm -rf ~; ls'
check deny main 'git push --force origin main'
check deny main 'git push --force-with-lease'
check deny main 'git push -f origin main'
check deny main 'git push -fu origin main'
check deny main 'git -C /srv/app push --force'
check deny main 'git reset --hard'
check deny main 'git reset --hard origin/main'
check deny main 'git reset HEAD~1 --hard'
check deny main 'git --no-pager reset --hard'
check deny main 'git clean -fd'
check deny main 'git clean -xfd'
check deny main 'git clean --force'
check deny main 'chmod -R 777 /'
check deny main 'chown -R me ~'
check deny main 'dd if=/dev/zero of=/dev/disk2'
check deny main 'dd if=x of=/dev/sda bs=1M'
check deny main 'while pgrep -f worker >/dev/null; do sleep 5; done'
check deny main "timeout 1h bash -c 'until ! pgrep -f worker; do sleep 5; done'"

# Plain push: subagents only, whatever the global options.
check allow main 'git push'
check allow main 'git push -u origin feature'
check deny sub 'git push'
check deny sub 'git push -u origin feature'
check deny sub 'git -C . push'
check deny sub 'git --no-pager push'
check deny sub 'git -c core.pager=cat push origin main'
check deny sub 'git -C "/path with space" push'
check deny sub 'git add x && git commit -m wip && git push'

# Text that names a command is not that command.
check allow sub 'echo "git push origin main"'
check allow sub "echo 'git reset --hard'"
check allow sub 'git commit -m "docs: never git push --force from a hook"'
check allow sub 'grep -rn "git clean -fd" hooks'
check allow sub 'ls  # then git push'
check allow main 'git log --grep="rm -rf ~"'
check allow sub "$(printf 'cat <<EOF\ngit push --force\nrm -rf ~\nEOF\necho done')"
check allow sub "$(printf "git commit -m \"\$(cat <<'EOF'\nfix: the \"git push\" gate\n\nEOF\n)\"")"
check allow sub 'cat <<<"git push"'

# A real command after a quote or a heredoc is still read.
check deny sub 'echo "done" && git push'
check deny main "$(printf 'cat <<EOF\ntext\nEOF\ngit reset --hard')"
check deny main "$(printf 'cat <<-EOF\n\ttext\n\tEOF\ngit reset --hard')"

# Neighbours of the patterns that used to match.
check allow main 'chmod -R 755 storage/'
check allow main 'chown -R www-data:www-data /var/www/html/'
check allow main 'rm -rf ./build/'
check allow main 'rm -rf ~/tmp/cache'
check allow main 'git clean -n'
check allow main 'git clean --dry-run'
check allow main 'git clean -nd'
check allow main 'git reset --soft HEAD~1'
check allow main 'dd if=/dev/zero of=/dev/null bs=1M count=1'
check allow main 'git status'
check allow main 'pgrep -f worker'

# The marker overrides.
check allow main 'git reset --hard  # allow-destructive'
check allow sub 'git push  # allow-destructive'

# prompt <expected: deny|ask> <caller: main|sub> <permission mode> <command>
# A PermissionRequest is answered by the decision object; no output leaves the prompt to the person.
prompt() {
  local payload out code got
  payload="$(jq -n --arg c "$4" --arg m "$3" --arg a "$2" \
    '{hook_event_name:"PermissionRequest", permission_mode:$m, tool_name:"Bash", tool_input:{command:$c}}
     + (if $a == "sub" then {agent_id:"a123"} else {} end)')"
  out="$(printf '%s' "$payload" | "$guard" 2>/dev/null)"
  code=$?
  if [[ "$code" == 0 && -z "$out" ]]; then
    got=ask
  elif [[ "$code" == 0 ]] && printf '%s' "$out" | jq -e '.hookSpecificOutput
      | .hookEventName == "PermissionRequest" and .decision.behavior == "deny" and (.decision.message | length > 0)
        and (has("permissionDecision") | not)' >/dev/null 2>&1; then
    got=deny
  else
    got="exit=$code $out"
  fi
  report "prompt $2 $3" "$1" "$got" "$4"
}

# Real commands that held a background subagent for hours, one without any rm.
# shellcheck disable=SC2016
stalls=(
  'touch $S/stop; sleep 12; rm -f $S/*.json $S/srv/pre.js'
  'rm -rf "$(cat $S/snap.path)"'
  'for f in ${(f)F}; do grep -n mask $f; done'
)
for stall in "${stalls[@]}"; do
  prompt deny sub bypassPermissions "$stall"
  prompt ask main bypassPermissions "$stall"
  prompt ask sub default "$stall"
  check allow sub "$stall"
done
prompt deny sub bypassPermissions 'rm -rf "$D"/*  # allow-destructive'

# Without jq the deny takes the exit 2 path, and the caller is unknown.
sandbox="$(mktemp -d)"
trap 'rm -rf "$sandbox"' EXIT
for tool in bash env cat grep python3; do
  ln -s "$(command -v "$tool")" "$sandbox/$tool"
done
printf '{"tool_input":{"command":"git push"}}' | PATH="$sandbox" /bin/bash "$guard" >/dev/null 2>&1
report no-jq 2 "$?" 'git push'
printf '{"tool_input":{"command":"git status"}}' | PATH="$sandbox" /bin/bash "$guard" >/dev/null 2>&1
report no-jq 0 "$?" 'git status'

printf '%d passed, %d failed\n' "$pass" "$fail"
[[ "$fail" == 0 ]]
