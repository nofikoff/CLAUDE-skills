#!/usr/bin/env bash
# /speckit-retire gates. Prints one line per gate and does NOT stop at the first failure — the
# author needs the whole work list at once, not one finding per run.
#
#   gates.sh dissolve|remove|abandoned NNN|NNN-slug [--branch B] [--release TAG] [--release-dir DIR] [--only in-branch]
#
# --only in-branch prints that one gate and stops: /speckit-revision asks only whether the integration
# branch holds the feature, and the greps over code trees and neighbour repos behind it are the cost.
#
# status: PASS · FAIL · SKIP (gate not applicable or nothing to check) · ASK (a human confirms).
# Exit codes: 0 all PASS/SKIP/ASK · 1 some FAIL · 2 usage error · 3 environment.
#
# Compatibility: bash 3.2, BSD/GNU grep. Everything repo-specific (code trees, neighbour repos,
# genre table, release location) is read in place — see common.sh next to this file.

set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
LEDGER="$HERE/ledger.sh"
PIN_DIR="$HOME/.claude/speckit/session"

die() { printf '%s\n' "$1" >&2; exit "${2:-2}"; }

# shellcheck source=common.sh
. "$HERE/common.sh" || die "нет $HERE/common.sh — установка skill неполная" 3

MODE="${1:-}"; NUM="${2:-}"
case "$MODE" in dissolve|remove|abandoned) ;; *) die "usage: gates.sh dissolve|remove|abandoned NNN|NNN-slug [--branch B] [--release TAG] [--release-dir DIR] [--only in-branch]" ;; esac
[ -n "$NUM" ] || die "usage: gates.sh $MODE NNN|NNN-slug [--branch B] [--release TAG] [--release-dir DIR] [--only in-branch]"
shift 2

BRANCH=""; RELEASE=""; RELEASE_DIR_FLAG="${SPECKIT_RELEASE_DIR:-}"; ONLY=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --branch) BRANCH="${2:-}"; shift 2 ;;
    --release) RELEASE="${2:-}"; shift 2 ;;
    --release-dir) RELEASE_DIR_FLAG="${2:-}"; shift 2 ;;
    --only) ONLY="${2:-}"; [ "$ONLY" = in-branch ] || die "--only знает один gate: in-branch"; shift 2 ;;
    *) die "неизвестный аргумент: $1" ;;
  esac
done

ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || die "не репозиторий git" 3
cd "$ROOT" || die "не могу перейти в $ROOT" 3
ROOT_CANON="$(pwd -P)"

# Package = (number, slug); ambiguous bare NNN exits 2 inside resolve_pkg.
resolve_pkg "$NUM"
NUM3="$PKG_NUM3"; KEY="$PKG_KEY"; SLUG="$PKG_SLUG"
FAILED=0

say() { printf 'gate:%-14s status:%-5s %s\n' "$1" "$2" "${3:-}"; [ "$2" = FAIL ] && FAILED=1; return 0; }

# Integration branch: the flag, else default_base (common.sh), else upstream, else HEAD.
resolve_branch() {
  [ -n "$BRANCH" ] && { printf '%s' "$BRANCH"; return; }
  default_base && return
  git rev-parse --abbrev-ref --symbolic-full-name '@{u}' 2>/dev/null || printf 'HEAD'
}

# A package artifact cited by BARE name: `data-model.md`, `research.md`, `contracts/x.md`. It carries
# no number, so the `specs/NNN-` check cannot see it. Nothing ties it to a number either, so this
# gate asks rather than fails: it is a work list for the dissolve.
BARE_ARTIFACT_RE='(^|[^A-Za-z0-9_./-])(spec|plan|research|data-model|quickstart|tasks)\.md|(^|[^A-Za-z0-9_./-])contracts/[A-Za-z0-9._-]+\.md'

# ------------------------------------------------------------------------------ G1: rival pin

# The gate does not require this session to be pinned TO the package: a batch retire removes other
# packages from a session working on its own. Only a RIVAL pin matters.
SESSION_ID="${CLAUDE_CODE_SESSION_ID:-}"

if [ -z "$ONLY" ]; then
  rival=""
  if [ -d "$PIN_DIR" ]; then
    for f in $(find "$PIN_DIR" -maxdepth 1 -name '*.json' -mtime -1 2>/dev/null); do
      [ "$SESSION_ID" ] && [ "$(basename "$f")" = "$SESSION_ID.json" ] && continue
      pin_repo="$(sed -n 's/.*"repo_root"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$f" | head -1)"
      # Canonicalised like the hook: /tmp vs /private/tmp or a symlinked checkout is the same repo.
      [ -n "$pin_repo" ] && [ "$(cd -P "$pin_repo" 2>/dev/null && pwd -P)" = "$ROOT_CANON" ] || continue
      pin_dir="$(sed -n 's/.*"feature_directory"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$f" | head -1)"
      case "$pin_dir" in "specs/$KEY"|"specs/$KEY/"*|*"/specs/$KEY"|*"/specs/$KEY/"*) rival="$(basename "$f" .json)"; break ;; esac
    done
  fi
  if [ -n "$rival" ]; then
    say rival-pin FAIL "пакет держит живая сессия $rival — она может быть в середине работы"
  else
    say rival-pin PASS
  fi

# ------------------------------------------------------------------------------ G3: clean tree

  if [ -z "$(git status --porcelain 2>/dev/null)" ]; then
    say clean-tree PASS
  elif [ -n "${SPECKIT_ALLOW_DIRTY:-}" ]; then
    say clean-tree SKIP "$(git status --porcelain | wc -l | tr -d ' ') изменённых файлов, SPECKIT_ALLOW_DIRTY=1 — делай commit выборочно, add -A тут запрещён"
  else
    say clean-tree FAIL "$(git status --porcelain | wc -l | tr -d ' ') изменённых файлов — перенос смешается с чужой правкой в одном commit. Сделай на них commit, спрячь через git stash, или, если они заведомо не пересекаются с retire, прогоняй с SPECKIT_ALLOW_DIRTY=1 и делай commit выборочно"
  fi
fi

# ------------------------------------------------- G4: the integration branch accepted the feature

# Trailer rule — its one home; /commit, /orchestrate-plan and /speckit-retire write by it:
# `Spec: NNN-slug` when another package, in the tree or in specs/RETIRED.md, has the same number
# (PKG_SHARED), else `Spec: NNN`. On a shared number a bare `Spec: NNN` names neither package.
if [ "$PKG_SHARED" = 1 ]; then
  trailer="$((10#$NUM3))-$SLUG"; want="Spec: $NUM3-$SLUG"
else
  trailer="$((10#$NUM3))(-$SLUG)?"; want="Spec: $NUM3"
fi

if [ "$MODE" = "abandoned" ]; then
  say in-branch SKIP "режим abandoned: работа не делалась; trailer commit — $want"
elif [ -z "$PKG_DIR" ]; then
  say in-branch FAIL "каталога specs/$KEY нет в дереве"
else
  br="$(resolve_branch)"
  last="$(git log -1 --format=%H -- "$PKG_DIR" 2>/dev/null)"
  # The package directory reaches the integration branch at /speckit-specify — BEFORE the code — so
  # its last commit does not answer "was the feature accepted": a package with no code written
  # passed as PASS. Ask for the implementation instead: a commit outside specs/ and docs/ with the
  # trailer of the rule above.
  impl="$(git log "$br" -E --grep="^Spec: *0*$trailer\$" --format=%H -- . ':!specs' ':!docs' 2>/dev/null | head -1)"
  if [ -z "$last" ]; then
    say in-branch FAIL "у $PKG_DIR нет ни одного commit"
  elif [ -n "$impl" ]; then
    say in-branch PASS "$br несёт ${impl%${impl#???????}} с trailer $(git log -1 --format=%B "$impl" | grep -E "^Spec: *0*$trailer\$" | head -1)"
  elif git merge-base --is-ancestor "$last" "$br" 2>/dev/null; then
    say in-branch ASK "в $br нет commit вне specs/ и docs/ с trailer $want. Каталог в ветке есть, но он про это не говорит — принята ли feature, подтверждает автор (docs-only пакет здесь и должен отвечать ASK)"
  else
    say in-branch FAIL "последний commit пакета не в $br — feature ещё не принята"
  fi
fi

[ -z "$ONLY" ] || exit "$FAILED"

# ------------------------------------------------------------------------------ G5: genre table

if [ "$MODE" = "remove" ]; then
  say genre-table SKIP "нужна на фазе растворения"
else
  table="$(genre_table_file)"
  if [ -n "$table" ]; then
    say genre-table PASS "$table"
  else
    say genre-table SKIP "таблица не найдена — раскладка пойдёт по таблице Receivers из /docs-for-agents (и по правилам жанра, если репозиторий пишет их прозой в CLAUDE.md или ADR), и это надо сказать автору"
  fi
fi

# ------------------------------------------------------------------- G6: dissolve happened first

if [ "$MODE" = "dissolve" ]; then
  state="$("$LEDGER" state "$KEY" 2>/dev/null)"
  case "$state" in
    "")          say dissolved-first PASS "номера нет в журнале — это первая фаза" ;;
    dissolved)   say dissolved-first FAIL "номер уже dissolved: повторное растворение продублирует перенесённое" ;;
    # Legacy journals still carry it; the tool no longer writes it (ledger.sh VALID_EVENTS).
    reopened)    say dissolved-first PASS "пакет восстановлен, идёт второй цикл" ;;
    *)           say dissolved-first FAIL "последнее событие '$state' — растворять нечего" ;;
  esac
elif [ "$MODE" = "remove" ]; then
  state="$("$LEDGER" state "$KEY" 2>/dev/null)"
  if [ "$state" = "dissolved" ]; then
    say dissolved-first PASS
  else
    say dissolved-first FAIL "последнее событие '${state:-нет}' — удалять можно только после dissolved (grep видит ссылки, но не замеры и не отвергнутые альтернативы)"
  fi
else
  say dissolved-first SKIP "режим abandoned: растворять нечего"
fi

# ----------------------------- G7: leftover references (except docs/adr/ and closed release records)

# Merged ADRs and closed release records are records of what already happened; the gate may not
# demand edits to them. The open release file (e.g. deployment/RELEASE.md) stays in scope — it is
# still being edited. Other live packages stay in scope too; a package whose last event is
# `dissolved` does not, because it leaves the tree at a release close like this one, and demanding
# edits to it would block a batch retire on text that is about to be removed.
# git grep: tracked files only, so vendor, node_modules and author-local notes drop out by .gitignore.
REL_DIR="$(release_dir "$RELEASE_DIR_FLAG")"
if [ "$MODE" = "dissolve" ]; then
  say no-refs SKIP "проверяется перед удалением"
else
  set -- -- . ':(exclude)docs/adr/'
  [ -n "$PKG_DIR" ] && set -- "$@" ":(exclude)$PKG_DIR/"
  [ -n "$REL_DIR" ] && set -- "$@" ":(exclude)$REL_DIR/"
  leaving=""
  for k in $("$LEDGER" keys 2>/dev/null); do
    [ "$("$LEDGER" state "$k" 2>/dev/null)" = "dissolved" ] || continue
    d="specs/$(speckit_num3 "${k%%-*}")-${k#*-}"
    [ -d "$d" ] && [ "$d" != "$PKG_DIR" ] || continue
    set -- "$@" ":(exclude)$d/"
    leaving="$leaving ${d#specs/}"
  done
  hits="$(git grep -nE "specs/0*$((10#$NUM3))-$SLUG([^A-Za-z0-9_-]|\$)" "$@" 2>/dev/null || true)"
  scope="не проверялись: сам пакет, docs/adr/${REL_DIR:+, $REL_DIR/}${leaving:+, пакеты в состоянии dissolved (уходят тем же путём):$leaving}"
  if [ -z "$hits" ]; then
    say no-refs PASS "ссылок нет ($scope)"
  else
    say no-refs FAIL "$(printf '%s\n' "$hits" | wc -l | tr -d ' ') ссылок осталось ($scope):"
    printf '%s\n' "$hits" | sed 's/^/    /' | head -20
  fi
fi

# ---------------------------------------------------- G7b: package artifacts cited by bare name

trees="$(code_trees | tr '\n' ' ')"
if [ -z "$trees" ]; then
  say bare-refs SKIP "ни одного дерева кода не нашлось; список — SPECKIT_CODE_TREES, .specify/code-trees.conf или дефолт skill"
else
  bare="$(code_grep "$BARE_ARTIFACT_RE" $trees)"
  if [ -z "$bare" ]; then
    say bare-refs PASS "код не цитирует артефакты пакетов по имени"
  else
    say bare-refs ASK "$(printf '%s\n' "$bare" | wc -l | tr -d ' ') цитат по голому имени — номера в них нет, поэтому чьи они, решает автор; всё, что относится к $KEY, переставить сейчас:"
    printf '%s\n' "$bare" | sed 's/^/    /' | head -40
  fi
fi

# --------------------------------------------------------------------------- G8: neighbour repos

neigh="$(neighbour_repos)"
if [ -z "$neigh" ]; then
  say neighbour-repos SKIP "список соседей пуст (SPECKIT_NEIGHBOUR_REPOS, .specify/neighbours.conf или neighbours.conf самого skill)"
else
  # With the slug, not the number alone: a neighbour numbers its own packages, and `specs/001-`
  # there is almost certainly its own. No slug in the tree or the journal — search by number and
  # accept false positives: staying silent here costs more than showing an extra repo.
  slug="$SLUG"
  needle="specs/0*$((10#$NUM3))-${slug}"
  found=""
  for repo in $neigh; do
    [ -d "$repo" ] || continue
    grep -rqEI "$needle" "$repo" $(prune_exclude_flags | tr '\n' ' ') 2>/dev/null \
      && found="$found $repo"
  done
  if [ -n "$found" ]; then
    say neighbour-repos FAIL "пакет цитируют:$found"
  else
    say neighbour-repos PASS
  fi
fi

# ------------------------------------------------------------------ G9/G10: human and release

if [ "$MODE" = "dissolve" ]; then
  say pr-describe SKIP
else
  say pr-describe ASK "описание MR сгенерировано? после retire генератор не найдёт пакет"
fi

if [ -z "$RELEASE" ]; then
  say release-folder SKIP "release не назван"
elif [ -z "$REL_DIR" ]; then
  say release-folder FAIL "каталог release неизвестен: нет ни deployment/releases/, ни строки про release с путём в жанровой таблице CLAUDE.md — передай --release-dir DIR (или SPECKIT_RELEASE_DIR)"
else
  folder=""
  for cand in "$REL_DIR/$RELEASE" "$REL_DIR/$(printf '%s' "$RELEASE" | tr '.' '-')"; do
    [ -d "$cand" ] && { folder="$cand"; break; }
  done
  if [ -n "$folder" ]; then
    say release-folder PASS "$folder"
  else
    say release-folder FAIL "$REL_DIR/$RELEASE не существует — Release в журнале указывал бы в никуда"
  fi
fi

exit "$FAILED"
