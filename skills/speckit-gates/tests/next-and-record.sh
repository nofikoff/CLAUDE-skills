#!/usr/bin/env bash
# Regression cases for the implement next-step and for the record → commit-alone order. Throwaway repo.
#   tests/next-and-record.sh        exit 0 = all pass
set -uo pipefail
unset SPECIFY_FEATURE_DIRECTORY

G="$(cd "$(dirname "$0")/../scripts" && pwd)/gates.sh"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
fail=0
ok() { printf 'ok   %s\n' "$1"; }
bad() { printf 'FAIL %s\n' "$1"; fail=1; }
has() { # name, needle, haystack
  case "$3" in *"$2"*) ok "$1" ;; *) bad "$1: no [$2] in: $3" ;; esac
}
hasnt() {
  case "$3" in *"$2"*) bad "$1: unexpected [$2] in: $3" ;; *) ok "$1" ;; esac
}

P=specs/001-x
cd "$T" && git init -q . && git config user.email t@t && git config user.name t
mkdir -p "$P/checklists" src
printf '# s\n\n## Clarifications\n\n- Q: x → A: y\n' > "$P/spec.md"
echo "# p" > "$P/plan.md"
echo "- [x] closed" > "$P/checklists/req.md"
printf '## Phase 1: Setup\n\n- [ ] T001 do it src/a\n' > "$P/tasks.md"
echo x > src/a
git add -A && git commit -qm init

status() { "$G" status --package "$P" 2>&1; }
gate_line() { status | grep "^gate:$1 "; }

# record refuses while the package carries uncommitted edits: the sha would not be the state checked
echo "- [ ] T002 more" >> "$P/tasks.md"
out="$("$G" record analyze clean --package "$P" 2>&1)"; rc=$?
[ "$rc" = 2 ] && ok "dirty package: record exits 2" || bad "dirty package: record exits 2, got $rc"
has "dirty package: names the file" "tasks.md" "$out"
[ ! -f "$P/gates.md" ] && ok "dirty package: no row written" || bad "dirty package: no row written"
"$G" record analyze clean --package "$P" --commit HEAD >/dev/null 2>&1 \
  && ok "explicit --commit is the caller's claim, not refused" || bad "explicit --commit refused"
git checkout -q -- "$P/tasks.md"; rm -f "$P/gates.md"

# a change outside the package does not block the record
echo y > src/a
"$G" record analyze clean --package "$P" >/dev/null 2>&1 && ok "dirt outside the package ignored" || bad "dirt outside the package ignored"
git checkout -q -- src/a

# commit gates.md alone → the row stays fresh; raw tasks.md → /plan → /plan-fix first
git add "$P/gates.md" && git commit -qm "chore: record analyze"
has "row committed alone stays fresh" "status:OK" "$(gate_line analyze)"
out="$(status)"
has "raw tasks.md: next is /plan" "implement → /plan $P/tasks.md → /plan-fix → /orchestrate-plan" "$out"

# plan-meta present (the /plan-fix output) → /orchestrate-plan directly
printf '\n### Step 1: Do it\n<!-- plan-meta:\nallowed_paths:\n  - "src/**"\n-->\n' >> "$P/tasks.md"
git add -A && git commit -qm "plan-fix"
has "artifact commit after the row makes it stale" "status:STALE" "$(gate_line analyze)"
"$G" record analyze clean --package "$P" >/dev/null 2>&1
git add "$P/gates.md" && git commit -qm "chore: record analyze"
out="$(status)"
has "orchestrate-ready: next is /orchestrate-plan" "implement → /orchestrate-plan $P/tasks.md" "$out"
hasnt "orchestrate-ready: no /plan detour" "/plan-fix" "$out"
hasnt "orchestrate-ready: no /speckit-implement" "/speckit-implement" "$out"

# a row committed together with another file reads STALE at once
"$G" record analyze clean --package "$P" >/dev/null 2>&1
echo z > src/a
git add -A && git commit -qm "mixed"
has "row committed with other files is stale" "status:STALE" "$(gate_line analyze)"

# git status failing (corrupt index) is not a clean package: record refuses loudly, writes nothing
rows_before=$(grep -c '^| analyze ' "$P/gates.md")
cp .git/index "$T.index" && echo garbage > .git/index
out="$("$G" record analyze clean --package "$P" 2>&1)"; rc=$?
cp "$T.index" .git/index && rm -f "$T.index"
[ "$rc" = 2 ] && ok "git status error: record exits 2" || bad "git status error: record exits 2, got $rc"
has "git status error: says so" "git status по $P не отработал" "$out"
has "git status error: git's own message reaches the caller" "index" "$out"
[ "$(grep -c '^| analyze ' "$P/gates.md")" = "$rows_before" ] && ok "git status error: no row written" || bad "git status error: no row written"

exit "$fail"
