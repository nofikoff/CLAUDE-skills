#!/usr/bin/env bash
# Context for /roadmap: branch, base, commits, diffstat, schema files, uncommitted changes.
# Read-only — not a single command that writes.
#
#   context.sh [BASE]
#
# A separate file rather than an inline line in SKILL.md: allowed-tools matches the command prefix,
# and a compound one-liner with `for`/`grep`/`head` matches no `Bash(git …:*)` — the skill would ask
# permission for its own context block on every run.
#
# Not a repo, or a given BASE that does not resolve → `BASE: UNRESOLVED — <reason>` and nothing else:
# silently substituting another base would report on someone else's range. No BASE given →
# auto-detection in the order shared with speckit-gates and speckit-retire (remote first: a stale
# local ref lies); none exists → `BASE: none` plus the uncommitted changes, which still carry a report.

set -uo pipefail

REQ="${1:-}"

if ! git rev-parse --show-toplevel >/dev/null 2>&1; then
  echo "BASE: UNRESOLVED — не репозиторий git, доклад строить не из чего"
  exit 0
fi

BASE=""
if [ -n "$REQ" ]; then
  if git rev-parse --verify -q "$REQ^{commit}" >/dev/null 2>&1; then
    BASE="$REQ"
  else
    echo "BASE: UNRESOLVED — '$REQ' не резолвится в этом репозитории"
    echo "BRANCH: $(git branch --show-current)"
    exit 0
  fi
else
  HEAD_BRANCH="$(git symbolic-ref -q --short refs/remotes/origin/HEAD 2>/dev/null || true)"
  for b in origin/staging staging "$HEAD_BRANCH" origin/main main origin/master master; do
    [ -n "$b" ] || continue
    if git rev-parse --verify -q "$b^{commit}" >/dev/null 2>&1; then BASE="$b"; break; fi
  done
fi

if [ -z "$BASE" ]; then
  echo "BASE: none"
  echo "BRANCH: $(git branch --show-current)"
  echo "ни staging, ни main, ни master не существуют — диапазон не построить, передай базу аргументом"
  echo "--- uncommitted ---"
  git status --porcelain | head -30
  exit 0
fi

echo "BASE: $BASE"
echo "BRANCH: $(git branch --show-current)"
echo "--- commits ---"
git log --oneline --no-decorate "$BASE..HEAD" 2>/dev/null | head -40
echo "--- diffstat ---"
git diff --stat "$BASE...HEAD" 2>/dev/null | tail -40
echo "--- schema files ---"
git diff --name-only "$BASE...HEAD" 2>/dev/null | grep -Ei 'migration|\.sql$|schema|entity|\.prisma$' | head -25
echo "--- uncommitted ---"
git status --porcelain | head -30
