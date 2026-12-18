#!/usr/bin/env bash
# Regression cases for the NNN-slug package key and for the vendor prune. Runs in a throwaway repo.
#   tests/package-key.sh        exit 0 = all pass
set -uo pipefail

S="$(cd "$(dirname "$0")/../scripts" && pwd)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
fail=0
ok() { printf 'ok   %s\n' "$1"; }
bad() { printf 'FAIL %s\n' "$1"; fail=1; }
expect() { # name, want, got
  [ "$2" = "$3" ] && ok "$1" || bad "$1: want [$2] got [$3]"
}

cd "$T" && git init -q . && git config user.email t@t && git config user.name t
mkdir -p specs/002-a specs/002-b specs/005-solo src/vendor/pkg
echo "# a" > specs/002-a/spec.md; echo "# b" > specs/002-b/spec.md; echo "# s" > specs/005-solo/spec.md
echo "see data-model.md" > src/vendor/pkg/x.php
echo "x" > src/app.php
git add -A && git commit -qm init

L="$S/ledger.sh"
SHA="$(git rev-parse HEAD)"

# two directories under one number
"$L" state 002 >/dev/null 2>"$T/err"; expect "bare shared number exits 2" 2 "$?"
grep -q "002-a" "$T/err" && grep -q "002-b" "$T/err" && ok "candidates listed" || bad "candidates listed"
expect "bare unique number resolves" "" "$("$L" state 005)"
expect "explicit key, fresh" "" "$("$L" state 002-a)"

# journal per pair: one package dissolved, the other still fresh
"$L" append 002 a dissolved - - - n >/dev/null
expect "state of dissolved pair" dissolved "$("$L" state 002-a)"
expect "state of its sibling" "" "$("$L" state 002-b)"
"$L" append 002 b dissolved - - - n >/dev/null; expect "sibling may dissolve itself" 0 "$?"
"$L" append 002 a dissolved - - - n >/dev/null 2>&1; expect "repeat dissolve of same pair refused" 1 "$?"
expect "numbers has one 002" 1 "$("$L" numbers | grep -c '^002$')"
expect "keys lists both pairs" "002-a 002-b" "$("$L" keys | tr '\n' ' ' | sed 's/ $//')"
"$L" validate >/dev/null; expect "validate with two slugs" 0 "$?"
expect "states lists every pair with its last event" "002-a	dissolved 002-b	dissolved" "$("$L" states | tr '\n' ' ' | sed 's/ $//')"

# journal slug vs a different slug in the tree (the 033 case)
"$L" append 005 old dissolved - - - n >/dev/null
"$L" append 005 old retired "$SHA" - - n >/dev/null
"$L" state 005 >/dev/null 2>&1; expect "bare number: tree slug + journal slug is ambiguous" 2 "$?"
expect "live package is not retired" "" "$("$L" state 005-solo)"
expect "old package is retired" retired "$("$L" state 005-old)"
expect "sha is per pair" "$SHA" "$("$L" sha 005-old)"
expect "no sha for sibling" "" "$("$L" sha 005-solo)"
expect "states agrees with state, last event wins" "retired" "$("$L" states | awk -F'\t' '$1 == "005-old" { print $2 }')"
printf '| 0006 | short | dissolved | - | - | - | n |\n' >> specs/RETIRED.md
expect "states pads the number as state resolves it" "dissolved" "$("$L" states | awk -F'\t' '$1 == "006-short" { print $2 }')"
expect "state of the same unpadded row" "dissolved" "$("$L" state 006-short)"

# gates / inventory
"$S/inventory.sh" 002 >/dev/null 2>&1; expect "inventory ambiguous exits 2" 2 "$?"
"$S/inventory.sh" 002-a >/dev/null 2>&1; expect "inventory with key works" 0 "$?"
g="$("$S/gates.sh" dissolve 005-solo 2>/dev/null)"
case "$g" in *"dissolved-first status:PASS"*) ok "live pkg passes dissolved-first" ;; *) bad "live pkg passes dissolved-first" ;; esac
"$S/gates.sh" dissolve 002 >/dev/null 2>&1; expect "gates ambiguous exits 2" 2 "$?"

# vendor prune: a vendor-only hit must not be reported
out="$(printf '%s\n' "$g" | grep 'bare-refs')"
case "$out" in *PASS*) ok "vendor tree pruned from bare-refs" ;; *) bad "vendor tree pruned: $out" ;; esac

# in-branch trailer rule: NNN-slug when the number is shared (tree or journal), else NNN
mkdir -p specs/007-uniq && echo "# u" > specs/007-uniq/spec.md
git add -A && git commit -qm "packages"
code_commit() { echo "$1" >> src/app.php; git add src/app.php && git commit -qm "feat: x" -m "Spec: $1"; }
inb() { "$S/gates.sh" dissolve "$1" --branch HEAD 2>/dev/null | grep '^gate:in-branch'; }
has() { case "$3" in *"$2"*) ok "$1" ;; *) bad "$1: no [$2] in: $3" ;; esac; }
hasnt() { case "$3" in *"$2"*) bad "$1: unexpected [$2] in: $3" ;; *) ok "$1" ;; esac; }

has "unique number: ASK names Spec: NNN" "status:ASK   в HEAD нет commit вне specs/ и docs/ с trailer Spec: 007." "$(inb 007)"
code_commit 007
has "unique number: bare Spec: NNN passes" "status:PASS" "$(inb 007)"

code_commit 002
has "shared in tree: bare Spec: NNN does not count" "status:ASK" "$(inb 002-a)"
has "shared in tree: ASK names Spec: NNN-slug" "trailer Spec: 002-a." "$(inb 002-a)"
code_commit 002-a
has "shared in tree: Spec: NNN-slug passes" "trailer Spec: 002-a" "$(inb 002-a | grep PASS)"
has "shared in tree: sibling not credited" "status:ASK" "$(inb 002-b)"
# two trailers in one commit: the evidence names the one that matched, not the last one
echo y >> src/app.php && git add src/app.php && git commit -qm "feat: y" -m $'Spec: 002-a\nSpec: 007'
has "two trailers: PASS names the matching one" "trailer Spec: 002-a" "$(inb 002-a | grep PASS)"
hasnt "two trailers: PASS does not name the other package" "Spec: 007" "$(inb 002-a)"

code_commit 005
has "shared via journal: bare Spec: NNN does not count" "trailer Spec: 005-solo." "$(inb 005-solo | grep ASK)"
has "abandoned still names the trailer" "trailer commit — Spec: 002-b" "$("$S/gates.sh" abandoned 002-b 2>/dev/null | grep '^gate:in-branch')"

# --only in-branch: the one gate /speckit-revision reads, without the greps over code trees and neighbours
only="$("$S/gates.sh" dissolve 007 --branch HEAD --only in-branch 2>&1)"
expect "--only in-branch prints that gate alone" "gate:in-branch" "$(printf '%s\n' "$only" | cut -c1-14)"
expect "--only in-branch prints one line" 1 "$(printf '%s\n' "$only" | wc -l | tr -d ' ')"
expect "--only in-branch says what the full run says" "$(inb 007)" "$only"
"$S/gates.sh" dissolve 007 --only no-refs >/dev/null 2>&1; expect "--only other than in-branch exits 2" 2 "$?"
"$S/gates.sh" dissolve 007 --only >/dev/null 2>&1; expect "--only without a name exits 2" 2 "$?"

exit "$fail"
