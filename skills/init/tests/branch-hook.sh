#!/usr/bin/env bash
# The speckit.branch-hook row of baseline.sh against each shape .specify/extensions.yml takes.
# Usage: bash ~/.claude/skills/init/tests/branch-hook.sh

set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
baseline="$here/../scripts/baseline.sh"
fixture="$here/fixtures/extensions-git-1.1.3.yml"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

fails=0
n=0

# Environment for the next check() only, as NAME=value words for env(1).
run_env=()

# $1 case name, $2 extensions.yml content ('-' = no file, '!' = no .specify/), $3 status, $4 evidence or fix substring,
# $5 optional substring the row must not contain
check() {
    local name=$1 content=$2 want=$3 needle=$4 banned=${5:-} repo="$work/$((++n))"
    mkdir -p "$repo" && git -C "$repo" init -q
    if [[ "$content" != '!' ]]; then
        mkdir -p "$repo/.specify"
        [[ "$content" == - ]] || printf '%s' "$content" >"$repo/.specify/extensions.yml"
    fi
    local got
    got=$(cd "$repo" && env ${run_env[@]+"${run_env[@]}"} bash "$baseline" 2>/dev/null | awk -F'\t' '$1 == "speckit.branch-hook"')
    run_env=()
    if [[ "$want" == absent ]]; then
        if [[ -z "$got" ]]; then echo "ok   $name"; else echo "FAIL $name: expected no row, got: $got"; fails=$((fails + 1)); fi
        return
    fi
    if [[ "$(cut -f2 <<<"$got")" == "$want" && "$got" == *"$needle"* && ( -z "$banned" || "$got" != *"$banned"* ) ]]; then
        echo "ok   $name"
    else
        local expected="$want with '$needle'"
        [[ -z "$banned" ]] || expected+=" and without '$banned'"
        echo "FAIL $name: expected $expected, got: ${got:-<no row>}"
        fails=$((fails + 1))
    fi
}

git_on=$(<"$fixture")
# Only the before_specify entry is switched off; the other git hooks stay enabled and must not count.
git_off=$(perl -0pe 's/(before_specify:\n  - extension: git\n    command: speckit.git.feature\n    enabled:) true/$1 false/' "$fixture")

check "no .specify/ — install row covers it" '!' absent ""
check "no extensions.yml" - ok "no .specify/extensions.yml"
check "git extension, branch hook enabled" "$git_on" fail "specify extension disable git"
check "git extension, branch hook disabled" "$git_off" ok "no enabled before_specify hook"
check "only after_* hooks (work-backend shape)" $'hooks:\n  after_analyze:\n    - extension: gates\n      command: speckit.gates\n      enabled: true\n' ok "no enabled before_specify hook"
check "enabled omitted counts as enabled" $'hooks:\n  before_specify:\n  - extension: git\n    command: speckit.git.feature\n' fail "speckit.git.feature (git)"
check "another extension's hook is the model's to read" $'hooks:\n  before_specify:\n  - extension: lint\n    command: speckit.lint.spec\n    enabled: true\n' pending "specify extension disable lint"
check "entry with no extension cannot be disabled by the CLI" $'hooks:\n  before_specify:\n  - command: speckit.custom\n' pending "delete the entry with no extension"
check "flow collection is reported, not passed" $'hooks:\n  before_specify: [ {command: speckit.git.feature} ]\n' warn "before_specify not checked"
check "empty before_specify" $'hooks:\n  before_specify:\n' ok "no enabled before_specify hook"

# Only an explicit false disables (speckit-specify's rule); a null command is no hook at all.
branch_hook_with() { printf 'hooks:\n  before_specify:\n  - extension: git\n    command: speckit.git.feature\n%s' "$1"; }
check "enabled: 0 counts as enabled" "$(branch_hook_with $'    enabled: 0\n')" fail "speckit.git.feature (git)"
check "enabled: ~ counts as enabled" "$(branch_hook_with $'    enabled: ~\n')" fail "speckit.git.feature (git)"
check "empty enabled counts as enabled" "$(branch_hook_with $'    enabled:\n')" fail "speckit.git.feature (git)"
check "enabled: no disables" "$(branch_hook_with $'    enabled: no\n')" ok "no enabled before_specify hook"
check "enabled: FALSE disables" "$(branch_hook_with $'    enabled: FALSE\n')" ok "no enabled before_specify hook"
check "command: null is no hook" $'hooks:\n  before_specify:\n  - extension: lint\n    command: null\n' ok "no enabled before_specify hook"
check "extension: null is no extension" $'hooks:\n  before_specify:\n  - extension: null\n    command: speckit.custom\n' pending "speckit.custom (?)"
check "empty value hiding the next entry is reported, not passed" \
    $'hooks:\n  before_specify:\n  - extension: lint\n    command: speckit.lint.spec\n    condition:\n  - extension: git\n    command: speckit.git.feature\n' \
    warn "hides the entries after it"
check "CRLF line ends" $'hooks:\r\n  before_specify:\r\n  - extension: git\r\n    command: speckit.git.feature\r\n    enabled: true\r\n' fail "speckit.git.feature (git)"

# perl's stderr on exit 0 is not hook lines: a locale it cannot set, a character outside Latin-1.
if [[ "$(LC_ALL=xx_XX.UTF-8 LANG=xx_XX.UTF-8 perl -e 1 2>&1)" == *locale* ]]; then
    run_env=(LC_ALL=xx_XX.UTF-8 LANG=xx_XX.UTF-8)
    check "broken locale, no before_specify" $'hooks:\n  after_analyze:\n    - extension: gates\n      command: speckit.gates\n' ok "no enabled before_specify hook"
    run_env=(LC_ALL=xx_XX.UTF-8 LANG=xx_XX.UTF-8)
    check "broken locale, a before_specify hook" "$(branch_hook_with '')" fail "before_specify enabled: speckit.git.feature (git) —" "perl"
else
    echo "skip broken-locale cases: perl sets xx_XX.UTF-8 without a warning here"
fi
check "non-ASCII command" $'hooks:\n  before_specify:\n  - extension: lint\n    command: speckit.проверка\n' pending "before_specify enabled: speckit.проверка (lint) —" "Wide character"

# A shadowing CPAN/Meta/YAML.pm on PERL5LIB stands in for a perl built without the module.
mkdir -p "$work/nolib/CPAN/Meta"
printf 'die "Can'\''t locate CPAN/Meta/YAML.pm in @INC\\n";\n' >"$work/nolib/CPAN/Meta/YAML.pm"
run_env=(PERL5LIB="$work/nolib")
check "no CPAN::Meta::YAML" "$(branch_hook_with '')" warn "perl/CPAN::Meta::YAML unavailable" "fix the YAML"
# Every command on PATH except perl.
mkdir -p "$work/noperl"
IFS=: read -ra path_dirs <<<"$PATH"
for d in "${path_dirs[@]}"; do
    for f in "$d"/*; do
        b=${f##*/}
        [[ -x "$f" && "$b" != perl* && ! -e "$work/noperl/$b" ]] && ln -s "$f" "$work/noperl/$b"
    done
done
run_env=(PATH="$work/noperl")
check "no perl" "$(branch_hook_with '')" warn "perl/CPAN::Meta::YAML unavailable" "fix the YAML"

echo "$((n - fails))/$n passed"
[[ "$fails" -eq 0 ]]
