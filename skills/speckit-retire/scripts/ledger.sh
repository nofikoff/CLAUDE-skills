#!/usr/bin/env bash
# Lifecycle journal of Spec Kit packages: specs/RETIRED.md.
#
# Row = event, a package's state = its last event, a package absent from the journal = active work.
# A package is the pair (Num, Slug): two packages may share a number, and then every command takes
# NNN-slug (a bare NNN works while the tree and the journal together name one slug).
# Rows are only appended: they are what restores content and what tells a live number from a gone
# one. They do not issue numbers — get-id does (~/.claude/CLAUDE.md §Spec-driven development).
#
# Compatibility: bash 3.2 (macOS), BSD and GNU grep/sed. No associative arrays, no grep -P.
#
# Exit codes: 0 success · 1 the event breaks the sequence (same meaning as FAIL in gates.sh: the
# check said "no") · 2 usage error · 3 environment or corrupted journal.

set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
VALID_EVENTS="dissolved retired abandoned reopened"

die() { printf '%s\n' "$1" >&2; exit "${2:-2}"; }

# shellcheck source=common.sh
. "$HERE/common.sh" || die "нет $HERE/common.sh — установка skill неполная" 3

# A package argument is NNN or NNN-slug; a bare number shared by two packages exits 2 (common.sh).
need_pkg() { resolve_pkg "${1:-}"; }

cmd_numbers() { event_rows | sed -E 's/^\| *([0-9]+) *\|.*/\1/' | awk '!seen[$0]++'; }

# Distinct NNN-slug keys, in order of first appearance.
cmd_keys() {
  local row
  event_rows | while IFS= read -r row; do printf '%s-%s\n' "$(cell "$row" 1)" "$(cell "$row" 2)"; done | awk '!seen[$0]++'
}

cmd_state() {
  local row; row="$(pkg_rows | tail -1)"
  [ -n "$row" ] || return 0
  cell "$row" 3
}

# `NNN-slug<TAB>state` of every package in the journal, in one pass: a caller asking about every
# package would otherwise pay a process per package. The number is normalized as resolve_pkg does.
cmd_states() {
  event_rows | awk -F'|' '
    {
      for (i = 2; i <= 4; i++) gsub(/^[ \t]+|[ \t]+$/, "", $i)
      k = sprintf("%03d-%s", $2 + 0, $3)
      if (!(k in st)) order[++n] = k
      st[k] = $4
    }
    END { for (i = 1; i <= n; i++) printf "%s\t%s\n", order[i], st[order[i]] }
  '
}

cmd_slug() { printf '%s' "$PKG_SLUG"; }

# Last non-empty sha of a package: dissolved has none, retired and abandoned do. abandoned also
# removes the directory from the tree, so without a sha it would be unrestorable, while the hook
# and --restore promise the opposite.
cmd_sha() {
  local sha="" row v
  while IFS= read -r row; do
    [ -n "$row" ] || continue
    v="$(cell "$row" 4)"
    case "$v" in ''|'-'|'—') ;; *) sha="$v" ;; esac
  done <<ROWS
$(pkg_rows)
ROWS
  printf '%s' "$sha"
}

# An unknown event means the journal was edited by hand: nothing further can be judged from it.
cmd_validate() {
  local bad=0
  while IFS= read -r row; do
    [ -n "$row" ] || continue
    local ev; ev="$(cell "$row" 3)"
    case " $VALID_EVENTS " in
      *" $ev "*) ;;
      *) printf 'повреждённая строка (событие "%s"): %s\n' "$ev" "$row" >&2; bad=1 ;;
    esac
  done <<EOF
$(event_rows)
EOF
  [ "$bad" = 0 ] || exit 3
  printf 'журнал в порядке: %s событий\n' "$(event_rows | wc -l | tr -d ' ')"
}

cmd_append() {
  [ "$#" -ge 6 ] || die "usage: ledger.sh append NNN <slug> <event> <sha|-> <release|-> <mr|-> [note]"
  local num slug event sha release mr note f
  num="$(speckit_num3 "$1")" || die "NNN должен быть числом, получено '$1'"
  slug="$2"; event="$3"; sha="$4"; release="$5"; mr="$6"
  note="${7:-}"

  case " $VALID_EVENTS " in
    *" $event "*) ;;
    *) die "неизвестное событие '$event'; допустимы: $VALID_EVENTS" ;;
  esac

  case "$slug$release$mr" in *'|'*) die "slug, release и MR не могут содержать '|'" ;; esac
  case "$sha" in
    ''|-) ;;
    # Full sha only: a short one turns ambiguous as history grows, and the journal outlives that.
    *) printf '%s' "$sha" | grep -Eq '^[0-9a-fA-F]{40}$' || die "sha должен быть полным, 40 шестнадцатеричных символов, или '-', получено '$sha' (git rev-parse <ref>)" ;;
  esac
  note="$(printf '%s' "$note" | sed 's/|/\\|/g')"

  # State is per (number, slug): two packages may share a number, and one's history is not the other's.
  PKG_NUM3="$num"; PKG_SLUG="$slug"
  local prev; prev="$(cmd_state)"
  case "$event" in
    retired)
      [ "$prev" = "dissolved" ] || die "перед 'retired' у пакета $num-$slug должно стоять 'dissolved' (сейчас: '${prev:-нет событий}'). Пакет без растворения удалять нельзя." 1
      ;;
    reopened)
      case "$prev" in retired|abandoned) ;; *) die "'reopened' допустим только после 'retired' или 'abandoned' (сейчас: '${prev:-нет событий}')" 1 ;; esac
      ;;
    abandoned)
      [ "$prev" = "abandoned" ] && die "пакет $num-$slug уже abandoned" 1
      ;;
    dissolved)
      [ "$prev" = "dissolved" ] && die "пакет $num-$slug уже dissolved" 1
      ;;
  esac

  [ "$event" = "abandoned" ] && [ -z "$note" ] && die "'abandoned' обязан нести причину в note"
  # retired/abandoned remove the directory, so they must leave the point restore.sh extracts it
  # from — without it --restore hits a tag that retire does not create. reopened names the sha the
  # directory was brought back from.
  case "$event" in
    retired|abandoned)
      { [ -z "$sha" ] || [ "$sha" = "-" ]; } && die "'$event' обязан нести sha состояния до удаления каталога"
      ;;
    reopened)
      { [ -z "$sha" ] || [ "$sha" = "-" ]; } && die "'reopened' обязан нести sha, из которого восстановлен каталог"
      ;;
  esac

  f="$(ledger_path)"
  if [ ! -f "$f" ]; then
    mkdir -p "$(dirname "$f")" || die "не могу создать $(dirname "$f")" 3
    {
      printf '# Retired packages\n\n'
      printf 'Журнал жизненного цикла пакетов `specs/NNN-*`: строка = событие, состояние номера = его последнее событие, отсутствие номера в списке — активная работа. Строки только дописываются: по ним восстанавливается содержимое (`git checkout <Sha> -- specs/NNN-*`) и проверяется, жив ли номер. Номер новой feature журнал не выдаёт.\n\n'
      printf 'События: `dissolved` — содержимое разложено по жанрам, ссылки переставлены; `retired` — каталог снят из дерева; `abandoned` — работа не будет сделана, каталог снят из дерева; `reopened` — каталог восстановлен. `Sha` у `retired` и `abandoned` — состояние **до** удаления: последний commit, где содержимое есть, поэтому восстанавливается сам `<Sha>`, а не его родитель.\n\n'
      printf '| Num | Slug | Event | Sha | Release | MR | Note |\n'
      printf '|-----|------|-------|-----|---------|----|------|\n'
    } > "$f" || die "не могу записать $f" 3
  fi

  printf '| %s | %s | %s | %s | %s | %s | %s |\n' \
    "$num" "$slug" "$event" "${sha:--}" "${release:--}" "${mr:--}" "$note" >> "$f" || die "не могу дописать $f" 3
  printf 'записано: %s | %s | %s → %s\n' "$num" "$slug" "$event" "$f"
}

case "${1:-}" in
  path)     ledger_path; printf '\n' ;;
  numbers)  cmd_numbers ;;
  keys)     cmd_keys ;;
  slugs)    [ "${2:-}" ] || die "usage: ledger.sh slugs NNN"; n3="$(speckit_num3 "$2")" || die "NNN должен быть числом, получено '$2'"; journal_slugs "$n3" ;;
  state)    [ "${2:-}" ] || die "usage: ledger.sh state NNN|NNN-slug"; need_pkg "$2"; cmd_state; printf '\n' ;;
  states)   cmd_states ;;
  slug)     [ "${2:-}" ] || die "usage: ledger.sh slug NNN|NNN-slug"; need_pkg "$2"; cmd_slug; printf '\n' ;;
  sha)      [ "${2:-}" ] || die "usage: ledger.sh sha NNN|NNN-slug"; need_pkg "$2"; cmd_sha; printf '\n' ;;
  validate) cmd_validate ;;
  append)   shift; cmd_append "$@" ;;
  *) die "usage: ledger.sh path|numbers|keys|states|slugs NNN|state PKG|slug PKG|sha PKG|validate|append …  (PKG = NNN or NNN-slug)" ;;
esac
