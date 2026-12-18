#!/usr/bin/env bash
# Content of a removed package — into a temporary directory OUTSIDE the repository.
#
#   restore.sh NNN|NNN-slug [--out DIR]
#
# Addressed by NNN or NNN-slug (bare NNN only while one slug owns the number): sha comes from the journal, because the slug may have changed over
# the package's life. Extracting into specs/ is refused — that would make restore a second path to
# resurrection, past the gates and past the journal; so the target is never inside the repo.
#
# Exit codes: 0 · 2 usage error / number not in the journal / last event `dissolved` (the directory
# is still in the tree) · 3 content unreachable.

set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
LEDGER="$HERE/ledger.sh"

die() { printf '%s\n' "$1" >&2; exit "${2:-2}"; }

# shellcheck source=common.sh
. "$HERE/common.sh" || die "нет $HERE/common.sh — установка skill неполная" 3

NUM="${1:-}"
[ -n "$NUM" ] || die "usage: restore.sh NNN|NNN-slug [--out DIR]"
shift

OUT=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --out) OUT="${2:-}"; shift 2 ;;
    *) die "неизвестный аргумент: $1" ;;
  esac
done

ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || die "не репозиторий git" 3
cd "$ROOT" || die "не могу перейти в $ROOT" 3
ROOT_CANON="$(pwd -P)"

resolve_pkg "$NUM"
NUM3="$PKG_NUM3"; SLUG="$PKG_SLUG"; KEY="$PKG_KEY"
STATE="$("$LEDGER" state "$KEY")"
SHA="$("$LEDGER" sha "$KEY")"

[ -n "$STATE" ] || die "пакета $KEY нет в журнале: восстанавливать нечего (каталог в дереве? см. ls specs/)" 2
[ -n "$SLUG" ] || die "в журнале нет slug для $NUM3 — строка повреждена" 3

PKG="specs/$KEY"

# dissolved leaves the directory in place until the release closes: there is nothing to restore,
# and falling through to the sha/tag lookup would report the package as lost.
if [ "$STATE" = "dissolved" ]; then
  die "каталог $PKG ещё в дереве (последнее событие: $STATE) — восстанавливать нечего, читай его на месте" 2
fi
# After retired/abandoned a directory under the old name is not the package: typically an empty
# shell recreated by setup-plan.sh's mkdir -p. The content still lives only at the recorded sha.
if [ -d "$PKG" ]; then
  printf 'внимание: каталог %s есть в дереве, хотя последнее событие — %s. Это не снятый пакет (скорее пустая оболочка, созданная заново); содержимое достаю из журнала, дерево не трогаю.\n\n' "$PKG" "$STATE" >&2
fi

if [ -z "$OUT" ]; then
  OUT="${TMPDIR:-/tmp}"
  OUT="${OUT%/}/speckit-restore-$KEY-$$"
fi
# The deepest EXISTING ancestor is canonicalised and the missing tail appended as text: `cd` is
# the only portable way to resolve `..` and symlinks, but creating the directory just to check it
# is not allowed — a refusal would then leave litter in the tree.
canon_target() {
  local p="$1" tail=""
  case "$p" in /*) ;; *) p="$PWD/$p" ;; esac
  while [ ! -d "$p" ] && [ "$p" != "/" ]; do
    tail="/$(basename "$p")$tail"
    p="$(dirname "$p")"
  done
  printf '%s%s' "$(cd "$p" 2>/dev/null && pwd -P)" "$tail"
}

# The target ITSELF is compared, not its parent: for `--out <repo root>` the parent lies outside
# the tree, a parent check passed, and tar put specs/NNN-* back into the working copy — exactly
# the second resurrection path this script forbids.
OUT_CANON="$(canon_target "$OUT")"
[ -n "$OUT_CANON" ] || die "не могу разрешить путь $OUT" 3
case "$OUT_CANON/" in
  "$ROOT_CANON"/*|"$ROOT_CANON"/)
    die "каталог назначения внутри репозитория ($OUT_CANON) — восстановление в дерево запрещено" 2 ;;
esac
mkdir -p "$OUT" || die "не могу создать $OUT" 3

extract_from() {
  git archive "$1" "$PKG" 2>/dev/null | tar -x -C "$OUT" 2>/dev/null
}

SOURCE=""
if [ -n "$SHA" ] && git cat-file -e "$SHA^{commit}" 2>/dev/null && extract_from "$SHA"; then
  SOURCE="sha $SHA"
elif git rev-parse --verify --quiet "spec/$KEY" >/dev/null 2>&1 && extract_from "spec/$KEY"; then
  SOURCE="тег spec/$KEY"
else
  rmdir "$OUT" 2>/dev/null
  die "содержимое недостижимо: sha ${SHA:-нет} не в этой копии истории, тега spec/$KEY тоже нет.
Если история ветки переписывалась (rebase, force-push), а тег не создавался — пакет утрачен." 3
fi

printf 'восстановлено из: %s\n' "$SOURCE"
printf 'состояние номера: %s\n' "$STATE"
printf 'каталог:          %s/%s\n' "$OUT" "$PKG"
printf '\nРабочее дерево не тронуто. Это рабочая копия для нового пакета: уже перенесённые факты\nостаются по своим новым адресам, повторное растворение их не дублирует.\n'
