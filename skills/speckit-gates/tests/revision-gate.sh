#!/usr/bin/env bash
# Regression cases for the revision gate and for a clarify gate that a revision line alone must not close. Throwaway repo.
#   tests/revision-gate.sh        exit 0 = all pass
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
rc_is() { [ "$2" = "$3" ] && ok "$1" || bad "$1: want exit $2, got $3"; }

# Every scored gate but the two under test is closed, so the exit code answers for them alone.
P=specs/021-x
cd "$T" && git init -q . && git config user.email t@t && git config user.name t
mkdir -p "$P/checklists"
echo "# p" > "$P/plan.md"
echo "- [x] closed" > "$P/checklists/req.md"
printf '## Phase 1\n\n- [x] T001 a\n\n## Session Map\n\n- [x] S1 Steps 1.1\n' > "$P/tasks.md"

spec() { # created (empty = no line), body of ## Clarifications, body of the next section
  { printf '# Feature Specification: X\n\n'
    [ -n "$1" ] && printf '**Created**: %s\n\n' "$1"
    printf '**Status**: Draft\n\n## Clarifications\n\n%b\n## User Scenarios & Testing\n\n%b\n' "$2" "${3:-}"
  } > "$P/spec.md"
}
Q='- Q: a → A: b\n'
REV='- Revision 2026-11-09: нечего закрывать\n'

spec 2026-11-09 "$Q$REV"
git add -A && git commit -qm init
"$G" record analyze clean --package "$P" >/dev/null 2>&1
git add "$P/gates.md" && git commit -qm "chore: record analyze"
# The cases below rewrite spec.md without committing: a commit would make the analyze row stale.

status() { "$G" status --package "$P" 2>&1; }
line() { printf '%s\n' "$2" | grep "^gate:$1 "; }

out="$(status)"; rc=$?
has "revision line in Clarifications: OK" "status:OK" "$(line revision "$out")"
rc_is "every gate closed: exit 0" 0 "$rc"

spec 2026-11-09 "$Q" "$REV"
has "revision line outside Clarifications does not count" "status:MISSING" "$(line revision "$(status)")"

spec 2026-11-09 "$Q"
out="$(status)"; rc=$?
has "created after REVISION_SINCE, no line: MISSING" "status:MISSING" "$(line revision "$out")"
rc_is "MISSING: exit 1" 1 "$rc"
has "MISSING: next is /speckit-revision NNN" "Первый незакрытый: revision → /speckit-revision 021" "$out"

for created in 2026-11-08 2026-10-01 ""; do
  spec "$created" "$Q"
  out="$(status)"; rc=$?
  has "created '${created:-absent}': INFO" "status:INFO" "$(line revision "$out")"
  rc_is "created '${created:-absent}': INFO leaves exit 0" 0 "$rc"
done

spec 2026-11-09 "$REV"
has "Clarifications with the revision line alone: clarify MISSING" "status:MISSING" "$(line clarify "$(status)")"

spec 2026-11-09 "$REV"'- Skipped 2026-11-09: фича однозначна\n'
has "Skipped inside Clarifications: clarify OK" "status:OK" "$(line clarify "$(status)")"

spec 2026-11-09 "$Q"
has "Q inside Clarifications: clarify OK" "status:OK" "$(line clarify "$(status)")"

spec 2026-11-09 "$REV" "$Q"
has "Q outside Clarifications does not count" "status:MISSING" "$(line clarify "$(status)")"

# The section as /speckit-clarify writes it: level 2, with its sessions at level 3 inside it.
SESSION='### Session 2026-11-10\n\n'
spec 2026-11-09 "$SESSION$Q"
has "Q under a ### Session: clarify OK" "status:OK" "$(line clarify "$(status)")"
spec 2026-11-09 "$SESSION$REV"
has "Revision under a ### Session: revision OK" "status:OK" "$(line revision "$(status)")"

# A level-3 heading is not the section of the template: MISSING with the reason, never an empty read of it.
{ printf '# Feature Specification: X\n\n**Created**: 2026-11-09\n\n**Status**: Draft\n\n### Clarifications\n\n'
  printf '%b%b\n## User Scenarios & Testing\n' "$SESSION" "$Q"; } > "$P/spec.md"
out="$(status)"
has "### Clarifications: clarify MISSING" "status:MISSING" "$(line clarify "$out")"
has "### Clarifications: the detail names level 2" "уровня 2" "$(line clarify "$out")"

exit "$fail"
