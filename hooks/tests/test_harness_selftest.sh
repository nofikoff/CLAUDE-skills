#!/usr/bin/env bash
# Table test for hooks/harness_selftest.py: `bash hooks/tests/test_harness_selftest.sh`.
# Runs on /usr/bin/python3 where present: the hook must work on the system python 3.9.

set -uo pipefail

here="$(cd "$(dirname "$0")/.." && pwd)"
hook="$here/harness_selftest.py"
py=/usr/bin/python3
[[ -x "$py" ]] || py="$(command -v python3)"
pass=0
fail=0
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
# Not a git repository, so the repository checks stay off unless a case points elsewhere.
mkdir -p "$tmp/plain"
export HARNESS_CLAUDE_DIR="$tmp/plain"

# expect <name> <ok|FAILED> <substring of additionalContext> [env assignments…]
# Checks the contract Claude Code reads: exit 0, SessionStart JSON on stdout, systemMessage iff FAILED.
expect() {
  local name="$1" status="$2" needle="$3" out code ctx event sysmsg why=""
  shift 3
  out="$(printf '%s' '{"hook_event_name":"SessionStart","source":"startup","model":"claude-opus-5-5"}' \
    | env "$@" "$py" -I "$hook" 2>/dev/null)"
  code=$?
  event="$(printf '%s' "$out" | jq -r '.hookSpecificOutput.hookEventName // empty' 2>/dev/null)"
  ctx="$(printf '%s' "$out" | jq -r '.hookSpecificOutput.additionalContext // empty' 2>/dev/null)"
  sysmsg="$(printf '%s' "$out" | jq -r '.systemMessage // empty' 2>/dev/null)"
  [[ "$code" == 0 ]] || why="exit $code"
  [[ "$event" == SessionStart ]] || why="${why:+$why; }hookEventName '$event'"
  [[ "$ctx" == "harness self-test $status"* && "$ctx" == *"$needle"* ]] || why="${why:+$why; }additionalContext"
  if [[ "$status" == FAILED ]]; then
    [[ "$sysmsg" == "harness self-test FAILED"* ]] || why="${why:+$why; }no systemMessage"
  else
    [[ -z "$sysmsg" ]] || why="${why:+$why; }systemMessage on ok"
  fi
  if [[ -z "$why" ]]; then
    pass=$((pass + 1))
  else
    fail=$((fail + 1))
    printf 'FAIL [%s] %s (expected %s containing %q)\n  got: %s\n' "$name" "$why" "$status" "$needle" "$out"
  fi
}

# settings <file> <guard command> [effortLevel] — a minimal settings.json registering the guard.
settings() {
  cat > "$1" <<EOF
{ "effortLevel": "${3:-xhigh}",
  "hooks": { "PreToolUse": [ { "matcher": "Bash", "hooks": [ { "type": "command", "command": "$2" } ] } ],
             "Stop": [ { "hooks": [ { "type": "command", "command": "npx -y some-tool" } ] } ] } }
EOF
}

# guard_at <dir> <body> — an executable guard.sh, since the hook finds the guard by that file name.
guard_at() {
  mkdir -p "$1"
  printf '#!/bin/bash\n%s\n' "$2" > "$1/guard.sh"
  chmod +x "$1/guard.sh"
}

mkdir -p "$tmp/hooks"
cp "$here/guard.sh" "$tmp/hooks/guard.sh"
chmod +x "$tmp/hooks/guard.sh"

settings "$tmp/ok.json" "$tmp/hooks/guard.sh"
expect "working guard" ok "guard denies" HARNESS_SETTINGS="$tmp/ok.json"
expect "model reported" ok "model claude-opus-5-5" HARNESS_SETTINGS="$tmp/ok.json"

settings "$tmp/missing.json" "$tmp/hooks/nope/guard.sh"
expect "missing hook file" FAILED "нет файла hook" HARNESS_SETTINGS="$tmp/missing.json"

guard_at "$tmp/exit1" 'exit 1'
settings "$tmp/exit1.json" "$tmp/exit1/guard.sh"
expect "guard exits 1 (renders as a notice, the command runs)" FAILED "кодом 1" HARNESS_SETTINGS="$tmp/exit1.json"

guard_at "$tmp/silent" 'exit 0'
settings "$tmp/silent.json" "$tmp/silent/guard.sh"
expect "guard allows the probe" FAILED "пропустил" HARNESS_SETTINGS="$tmp/silent.json"

guard_at "$tmp/binary" "printf '\\377\\376'"
settings "$tmp/binary.json" "$tmp/binary/guard.sh"
expect "guard prints non-UTF-8" FAILED "пропустил" HARNESS_SETTINGS="$tmp/binary.json"

printf '#!/bin/bash\nexit 0\n' > "$tmp/hooks/other_name.sh"
chmod +x "$tmp/hooks/other_name.sh"
settings "$tmp/notreg.json" "$tmp/hooks/other_name.sh"
expect "guard not registered" FAILED "не зарегистрирован" HARNESS_SETTINGS="$tmp/notreg.json"

chmod -x "$tmp/hooks/guard.sh"
expect "guard not executable" FAILED "не исполняемый" HARNESS_SETTINGS="$tmp/ok.json"
chmod +x "$tmp/hooks/guard.sh"

mkdir -p "$tmp/emptybin"
expect "jq missing" FAILED "jq не найден" HARNESS_SETTINGS="$tmp/ok.json" PATH="$tmp/emptybin:/bin"

printf '{ not json' > "$tmp/bad.json"
expect "settings unreadable" FAILED "settings.json не читается" HARNESS_SETTINGS="$tmp/bad.json"

printf '[]' > "$tmp/list.json"
expect "settings is not an object" FAILED "не JSON object" HARNESS_SETTINGS="$tmp/list.json"

printf '{"hooks": {"Stop": "x"}}' > "$tmp/shape.json"
expect "malformed hooks still yield the line" FAILED "self-test упал" HARNESS_SETTINGS="$tmp/shape.json"

mkdir -p "$tmp/home/hooks"
cp "$here/guard.sh" "$tmp/home/hooks/guard.sh"
chmod +x "$tmp/home/hooks/guard.sh"
# The heredoc keeps ${HOME} literal in the file; the hook must expand it the way the shell would.
settings "$tmp/var.json" '${HOME}/hooks/guard.sh'
expect "\${HOME} in a hook command" ok "guard denies" HARNESS_SETTINGS="$tmp/var.json" HOME="$tmp/home"

settings "$tmp/projvar.json" "$tmp/hooks/guard.sh"
printf '%s' "$(jq '.hooks.Stop[0].hooks[0].command = "$CLAUDE_PROJECT_DIR/.claude/hooks/x.sh"' "$tmp/projvar.json")" > "$tmp/projvar.json"
expect "unset variable is unknown, not missing" ok "guard denies" HARNESS_SETTINGS="$tmp/projvar.json"

# statusline <file> <command> — the ok settings plus a statusLine.
statusline() { jq --arg c "$2" '.statusLine = {type: "command", command: $c}' "$tmp/ok.json" > "$1"; }
printf '#!/bin/bash\nexit 0\n' > "$tmp/statusline-command.sh"
chmod +x "$tmp/statusline-command.sh"
statusline "$tmp/sl-ok.json" "$tmp/statusline-command.sh"
expect "status line script present" ok "status line script" HARNESS_SETTINGS="$tmp/sl-ok.json"
statusline "$tmp/sl-missing.json" "$tmp/nope/statusline-command.sh"
expect "status line script missing" FAILED "нет скрипта строки состояния" HARNESS_SETTINGS="$tmp/sl-missing.json"
chmod -x "$tmp/statusline-command.sh"
expect "status line script not executable" FAILED "строка состояния не исполняемая" HARNESS_SETTINGS="$tmp/sl-ok.json"
statusline "$tmp/sl-npx.json" "npx -y ccstatusline@latest"
expect "status line without a local script" ok "guard denies" HARNESS_SETTINGS="$tmp/sl-npx.json"

# usage_hook <dir> — settings.json at <dir>/settings.json registering <dir>/usage_line.py on UserPromptSubmit.
usage_hook() {
  jq --arg c "python3 -I $1/usage_line.py" '.hooks.UserPromptSubmit = [{hooks: [{type: "command", command: $c}]}]' \
    "$tmp/ok.json" > "$1/settings.json"
}
mkdir -p "$tmp/uh-ok" "$tmp/uh-broken" "$tmp/uh-exit"
cp "$here/usage_line.py" "$here/usage.py" "$tmp/uh-ok/"
usage_hook "$tmp/uh-ok"
expect "usage hook runs clean" ok "usage hook runs clean" HARNESS_SETTINGS="$tmp/uh-ok/settings.json" USAGE_DIR="$tmp/uh-ok/u"
cp "$here/usage_line.py" "$tmp/uh-broken/"
printf 'def broken(:\n' > "$tmp/uh-broken/usage.py"
usage_hook "$tmp/uh-broken"
expect "usage.py that does not import" FAILED "SyntaxError at usage_line.py" HARNESS_SETTINGS="$tmp/uh-broken/settings.json" USAGE_DIR="$tmp/uh-broken/u"
printf 'import sys\nsys.exit(1)\n' > "$tmp/uh-exit/usage_line.py"
usage_hook "$tmp/uh-exit"
expect "usage hook exits 1" FAILED "usage_line.py вышел с кодом 1" HARNESS_SETTINGS="$tmp/uh-exit/settings.json" USAGE_DIR="$tmp/uh-exit/u"

settings "$tmp/effort.json" "$tmp/hooks/guard.sh" ultra
expect "unknown effortLevel is reported, not failed" ok "not a level this check knows" HARNESS_SETTINGS="$tmp/effort.json"

# A ~/.claude that is a git repository: leak hooks wired through core.hooksPath, one link into private/,
# the denylist the hooks read, and gitleaks on PATH (a stub: the hook only looks it up).
repo="$tmp/repo"
mkdir -p "$repo/githooks" "$repo/rules" "$repo/private/rules" "$tmp/fakebin"
git -C "$repo" init -q
for h in pre-commit pre-merge-commit commit-msg pre-push; do printf '#!/bin/bash\n' > "$repo/githooks/$h"; chmod +x "$repo/githooks/$h"; done
printf 'x\n' > "$repo/private/rules/private.md"
printf '# synthetic list\n' > "$repo/private/denylist.tsv"
ln -s ../private/rules/private.md "$repo/rules/private.md"
git -C "$repo" config core.hooksPath githooks
printf '#!/bin/bash\n' > "$tmp/fakebin/gitleaks"
chmod +x "$tmp/fakebin/gitleaks"
# repo_expect <name> <ok|FAILED> <needle> [env…] — the repository above, gitleaks found.
repo_expect() {
  local name="$1" status="$2" needle="$3"
  shift 3
  expect "$name" "$status" "$needle" HARNESS_SETTINGS="$tmp/ok.json" HARNESS_CLAUDE_DIR="$repo" PATH="$tmp/fakebin:$PATH" "$@"
}
repo_expect "leak hooks wired" ok "leak hooks wired"
expect "not a git repository: no hook check" ok "guard denies" HARNESS_SETTINGS="$tmp/ok.json"
git -C "$repo" config core.hooksPath "$repo/githooks"
repo_expect "absolute hooksPath to the same directory" ok "leak hooks wired"
git -C "$repo" config core.hooksPath x
repo_expect "core.hooksPath elsewhere" FAILED "core.hooksPath не githooks"
git -C "$repo" config --unset core.hooksPath
repo_expect "core.hooksPath unset" FAILED "core.hooksPath не githooks"
git -C "$repo" config core.hooksPath githooks
chmod -x "$repo/githooks/pre-push"
repo_expect "a leak hook not executable" FAILED "core.hooksPath не githooks"
chmod +x "$repo/githooks/pre-push"
chmod -x "$repo/githooks/pre-merge-commit"
repo_expect "pre-merge-commit not executable" FAILED "не исполняемые githooks/pre-merge-commit"
chmod +x "$repo/githooks/pre-merge-commit"
# /usr/bin:/bin holds git and jq but no gitleaks.
expect "gitleaks not on PATH" FAILED "gitleaks не найден" HARNESS_SETTINGS="$tmp/ok.json" HARNESS_CLAUDE_DIR="$repo" PATH="/usr/bin:/bin"
mv "$repo/private/denylist.tsv" "$repo/private/denylist.tsv.lost"
repo_expect "private/ without the denylist" FAILED "нет private/denylist.tsv"
mkdir "$repo/private/denylist.tsv"
repo_expect "denylist is a directory, not a file" FAILED "нет private/denylist.tsv"
rmdir "$repo/private/denylist.tsv"
mv "$repo/private/denylist.tsv.lost" "$repo/private/denylist.tsv"
rm "$repo/private/rules/private.md"
repo_expect "link into private/ is broken" FAILED "битая ссылка приватной части: rules/private.md"
rm "$repo/rules/private.md"
repo_expect "private/ with its denylist and no links" ok "leak hooks wired"
# A public clone has no private/ at all: nothing to check there, only the hooks.
rm -r "$repo/private"
repo_expect "public clone without private/" ok "leak hooks wired"
# A link into private/ with the whole directory gone: the list is lost too, not only the link.
ln -s ../private/rules/private.md "$repo/rules/private.md"
repo_expect "a link without private/" FAILED "нет private/denylist.tsv"
rm "$repo/rules/private.md"

# The deferred runner (skills/later): installed is what has a LaunchAgent, whatever became of its heartbeat.
mkdir -p "$tmp/runner/deferred"
beat="$tmp/runner/deferred/heartbeat"
runner() {
  expect "$1" "$2" "$3" HARNESS_SETTINGS="$tmp/ok.json" HARNESS_CLAUDE_DIR="$tmp/runner" HARNESS_AWAKE_SECONDS="$4" \
    HARNESS_RUNNER_PLIST="$tmp/runner/agent.plist"
}
runner "deferred runner not installed" ok "guard denies" 9000
touch -t 202601010000 "$tmp/runner/agent.plist"
runner "deferred runner has never finished a pass" FAILED "журнал отложенных задач молчит" 9000
echo '{"undelivered": 0}' > "$beat"
runner "deferred runner alive" ok "deferred runner alive" 9000
echo '{"undelivered": 2}' > "$beat"
runner "deferred runner cannot deliver" FAILED "не может отправить сообщений: 2" 9000
echo 'x' > "$beat"
runner "deferred runner with a broken heartbeat" FAILED "не читается" 9000
echo '{"undelivered": 0}' > "$beat"
touch -t 202601010000 "$beat"
runner "deferred runner silent" FAILED "журнал отложенных задач молчит" 9000
runner "deferred runner silent because the Mac slept" ok "the Mac woke recently" 60

# Smoke of this machine's own settings.json and repository: red here means the author's live harness is broken.
expect "live settings.json (author's machine)" ok "guard denies" HARNESS_CLAUDE_DIR=

printf '%d passed, %d failed\n' "$pass" "$fail"
[[ "$fail" == 0 ]]
