#!/usr/bin/env bash
# Which Spec Kit package this session works on — one pointer per session id,
# instead of the one-per-checkout `.specify/feature.json`.
#
# Store: ~/.claude/speckit/session/<CLAUDE_CODE_SESSION_ID>.json
# Reader: ~/.claude/hooks/speckit_feature.sh, which turns the pin into
# SPECIFY_FEATURE_DIRECTORY on every `.specify/scripts/bash/*` call.
#
# Usage:
#   pin.sh show
#   pin.sh set <NNN | specs/NNN-slug | slug-fragment>
#   pin.sh clear
#   pin.sh list        # every live pin on this machine, for "who holds 022?"
#
# Exit: 0 ok, 2 usage/lookup error.

set -uo pipefail

PIN_DIR="$HOME/.claude/speckit/session"
MAX_PIN_AGE_DAYS=30

die() { printf 'speckit-use: %s\n' "$1" >&2; exit 2; }

command -v jq >/dev/null 2>&1 || die "нужен jq"

SESSION_ID="${CLAUDE_CODE_SESSION_ID:-}"
[[ -n "$SESSION_ID" ]] || die "CLAUDE_CODE_SESSION_ID пуст — запусти скрипт из сессии Claude Code"

REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null || true)"
[[ -n "$REPO_ROOT" ]] || die "не репозиторий git"

PIN_FILE="$PIN_DIR/$SESSION_ID.json"

# Sessions are not closed cleanly, so nothing ever deletes its own pin.
prune() {
  [[ -d "$PIN_DIR" ]] || return 0
  find "$PIN_DIR" -maxdepth 1 -name '*.json' -mtime "+$MAX_PIN_AGE_DAYS" -delete 2>/dev/null || true
}

show() {
  if [[ ! -f "$PIN_FILE" ]]; then
    printf 'pin: нет — сессия пойдёт по общему .specify/feature.json (%s)\n' \
      "$(feature_json_value || printf 'пуст')"
    return 0
  fi
  local fd rr at
  fd="$(jq -r '.feature_directory // empty' "$PIN_FILE")"
  rr="$(jq -r '.repo_root // empty' "$PIN_FILE")"
  at="$(jq -r '.set_at // empty' "$PIN_FILE")"
  if [[ "$rr" != "$REPO_ROOT" ]]; then
    printf 'pin: %s — но он поставлен в другом репозитории (%s), здесь не применяется\n' "$fd" "$rr"
    return 0
  fi
  if [[ ! -d "$REPO_ROOT/$fd" ]]; then
    printf 'pin: %s — каталога нет, указатель мёртвый\n' "$fd"
    return 0
  fi
  printf 'pin: %s (с %s)\n' "$fd" "$at"
  printf 'общий .specify/feature.json: %s — сессия его не читает\n' "$(feature_json_value || printf 'пуст')"
}

# Fails on an empty value too, so callers print their fallback instead of "()".
feature_json_value() {
  local fj="$REPO_ROOT/.specify/feature.json" v
  [[ -f "$fj" ]] || return 1
  v="$(jq -r '.feature_directory // empty' "$fj" 2>/dev/null)" || return 1
  [[ -n "$v" ]] || return 1
  printf '%s' "$v"
}

resolve() {
  local arg="$1" candidates=() c
  arg="${arg%/}"

  if [[ "$arg" == */* ]]; then
    local rel="${arg#"$REPO_ROOT"/}"
    rel="${rel#./}"
    # The hook exports the pin as SPECIFY_FEATURE_DIRECTORY, so anything but a package dir would
    # point every Spec Kit script at a non-package.
    [[ "$rel" == specs/* && "${rel#specs/}" != */* && "$rel" != *..* ]] \
      || die "путь должен быть каталогом пакета specs/NNN-<slug> этого репозитория: $arg"
    [[ -d "$REPO_ROOT/$rel" ]] || die "нет каталога: $rel"
    printf '%s' "$rel"
    return 0
  fi

  local pattern
  if [[ "$arg" =~ ^[0-9]+$ ]]; then
    # 22 and 022 name the same package; longer numbers are used as typed.
    if [[ ${#arg} -lt 3 ]]; then
      pattern="$(printf '%03d' "$((10#$arg))")-*"
    else
      pattern="$arg-*"
    fi
  else
    pattern="*$arg*"
  fi

  for c in "$REPO_ROOT/specs/"$pattern; do
    [[ -d "$c" ]] && candidates+=("specs/$(basename "$c")")
  done

  if [[ ${#candidates[@]} -eq 0 ]]; then
    die "под '$arg' нет пакета в specs/"
  fi
  if [[ ${#candidates[@]} -gt 1 ]]; then
    printf 'speckit-use: под '\''%s'\'' подходит несколько пакетов:\n' "$arg" >&2
    printf '  %s\n' "${candidates[@]}" >&2
    exit 2
  fi
  printf '%s' "${candidates[0]}"
}

case "${1:-show}" in
  show)
    show
    ;;
  set)
    [[ $# -ge 2 ]] || die "нужен аргумент: NNN, specs/NNN-slug или кусок slug"
    feature_dir="$(resolve "$2")" || exit 2
    mkdir -p "$PIN_DIR" || die "не создаётся $PIN_DIR"
    jq -cn --arg fd "$feature_dir" --arg rr "$REPO_ROOT" --arg at "$(date -u +%FT%TZ)" \
      '{feature_directory:$fd,repo_root:$rr,set_at:$at,source:"speckit-use"}' > "$PIN_FILE" \
      || die "не пишется $PIN_FILE"
    prune
    printf 'pin: %s — только для этой сессии\n' "$feature_dir"
    printf 'общий .specify/feature.json не тронут: %s\n' "$(feature_json_value || printf 'пуст')"
    ;;
  clear)
    rm -f "$PIN_FILE"
    printf 'pin снят — сессия вернулась на общий .specify/feature.json (%s)\n' \
      "$(feature_json_value || printf 'пуст')"
    ;;
  list)
    [[ -d "$PIN_DIR" ]] || { printf 'ни одного pin нет\n'; exit 0; }
    found=0
    for f in "$PIN_DIR"/*.json; do
      [[ -f "$f" ]] || continue
      found=1
      sid="$(basename "$f" .json)"
      mark=' '
      [[ "$sid" == "$SESSION_ID" ]] && mark='*'
      printf '%s %s  %s  %s  %s\n' "$mark" "${sid:0:8}" \
        "$(jq -r '.feature_directory // "?"' "$f")" \
        "$(jq -r '.set_at // "?"' "$f")" \
        "$(jq -r '.repo_root // "?"' "$f")"
    done
    [[ $found -eq 1 ]] || printf 'ни одного pin нет\n'
    ;;
  *)
    die "неизвестная команда: $1 (show | set <NNN> | clear | list)"
    ;;
esac
