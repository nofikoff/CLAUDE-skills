#!/usr/bin/env bash
# Package inventory before dissolving: what is inside and who references it from outside.
#
#   inventory.sh NNN|NNN-slug
#
# Reference classification is a PROPOSAL by location, not a verdict. The rule the author decides
# by: a reference is contractual if it is how someone learns a fact the code or another team needs;
# provenance if it explains where a decision came from. Location gives a first approximation;
# `docs/techdebt/` cannot be guessed at all — it holds both.
#
# Exit codes: 0 · 2 usage error · 3 environment.

set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"

die() { printf '%s\n' "$1" >&2; exit "${2:-2}"; }

# shellcheck source=common.sh
. "$HERE/common.sh" || die "нет $HERE/common.sh — установка skill неполная" 3

NUM="${1:-}"
[ -n "$NUM" ] || die "usage: inventory.sh NNN|NNN-slug"

ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || die "не репозиторий git" 3
cd "$ROOT" || die "не могу перейти в $ROOT" 3

resolve_pkg "$NUM"
NUM3="$PKG_NUM3"; PKG="$PKG_DIR"
[ -n "$PKG" ] || die "каталога specs/$PKG_KEY нет в дереве (уже снят? см. ledger.sh state $PKG_KEY)" 2

printf '== Содержимое %s\n\n' "$PKG"
total=0
for f in $(find "$PKG" -type f -name '*.md' | sort); do
  n="$(wc -l < "$f" | tr -d ' ')"
  total=$((total + n))
  printf '  %-58s %5s строк\n' "${f#"$PKG"/}" "$n"
done
printf '\n  итого %s строк\n\n' "$total"

printf '== Разделы, из которых берутся пункты раскладки\n\n'
grep -nE '^#{2,3} ' "$PKG"/*.md 2>/dev/null | sed 's|^|  |' | head -40
printf '\n'

printf '== Ссылки на пакет снаружи\n\n'
# Tracked files only (vendor, node_modules and author-local notes fall out by .gitignore), and
# other live packages stay in: their references need re-pointing like any other.
HITS="$(git grep -nE "specs/0*$((10#$NUM3))-$PKG_SLUG([^A-Za-z0-9_-]|\$)" -- . ":(exclude)$PKG/" 2>/dev/null || true)"

if [ -z "$HITS" ]; then
  printf '  ссылок нет\n'
  exit 0
fi

emit_group() {
  local title="$1" pattern="$2" invert="${3:-}"
  local rows
  if [ -n "$invert" ]; then
    rows="$(printf '%s\n' "$HITS" | grep -vE "$pattern" || true)"
  else
    rows="$(printf '%s\n' "$HITS" | grep -E "$pattern" || true)"
  fi
  [ -n "$rows" ] || return 0
  printf '  --- %s (%s)\n' "$title" "$(printf '%s\n' "$rows" | wc -l | tr -d ' ')"
  printf '%s\n' "$rows" | sed 's/^/    /'
  printf '\n'
}

# Code trees are read from the repo (common.sh), not pinned to one stack. An empty list cannot go
# into the alternation: `(|)` matches every line and would pull all output into the first group.
CODE_RE="$(code_trees_re)"
[ -n "$CODE_RE" ] || CODE_RE='__no_code_tree__'
# deployment/ holds the open release file (RELEASE.md), still edited until the release closes: a
# reference there is how the person running the release learns the fact, so it is re-pointed.
# .claude/rules/ holds the code-bound half of the documentation map.
DOC_RE='docs/specs/|docs/CLAUDE\.md|CLAUDE\.md|\.claude/rules/|deployment/'
REL_DIR="$(release_dir "${SPECKIT_RELEASE_DIR:-}")"
[ -n "$REL_DIR" ] && DOC_RE="$DOC_RE|$(printf '%s' "$REL_DIR" | sed 's/[.[\*^$]/\\&/g')/"

emit_group 'КОНТРАКТ — код цитирует, нужен новый адрес' "^($CODE_RE)/"
emit_group 'КОНТРАКТ — документация-контракт и карта' "^($DOC_RE)"
emit_group 'КОНТРАКТ — другой живой пакет specs/' '^specs/'
emit_group 'PROVENANCE — слитый ADR: правится только строкой Correction, Related остаётся битым' '^docs/adr/'
emit_group 'НЕЯСНО — techdebt держит и контракты, и происхождение: решает автор' '^docs/techdebt/'
emit_group 'PROVENANCE — прочее' "^($CODE_RE)/|^($DOC_RE)|^specs/|^docs/adr/|^docs/techdebt/" invert
