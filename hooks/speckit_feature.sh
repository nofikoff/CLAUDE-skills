#!/usr/bin/env bash
# PreToolUse(Bash|Edit|Write) hook: which Spec Kit feature belongs to THIS session.
#
# `.specify/feature.json` is one slot per checkout and last-writer-wins: two
# sessions working on two packages in one checkout overwrite each other's pointer,
# and the loser silently plans against the winner's package. This hook replaces
# that single slot with one pointer per session id.
#
# Store: ~/.claude/speckit/session/<session_id>.json
#        {"feature_directory":"specs/NNN-slug","repo_root":"/abs/path","set_at":"..."}
#   set by /speckit-use, and by this hook when a command tries to stamp feature.json.
#
# Roles, all on PreToolUse (rules/speckit-session-feature.md keeps only the why):
#   Bash calling .specify/scripts/bash/*.sh or speckit-gates' gates.sh
#       → prepend `export SPECIFY_FEATURE_DIRECTORY=<pin> SPECIFY_FEATURE_NO_PERSIST=1;`
#         (updatedInput). The first is the top of upstream's own resolution order
#         in common.sh:get_feature_paths, so every downstream path follows; the
#         second (Spec Kit >= 1.0.11) stops that same resolution from stamping the
#         pin into feature.json. Older scripts ignore it and keep stamping.
#         SPECIFY_FEATURE_DIRECTORY= or --package typed into the command outranks the pin.
#   Edit/Write of .specify/feature.json
#       → record the intended value as THIS session's pin, then deny the write.
#         /speckit-specify stamps that file by hand, so a session that creates a
#         feature pins itself with no extra step.
#   Bash writing .specify/feature.json while a pin exists
#       → deny (the pin already answers the question the file was asked);
#         a `SPECKIT_RETIRE=1` command clearing it is exempt.
#   setup-plan / setup-tasks / check-prerequisites resolving a package the retire
#   ledger marks retired or abandoned
#       → deny with the `/speckit-retire --restore` hint (setup-plan would mkdir it back).
#   Unpinned session while another pin in this repo, touched within a day, names a package
#       → additionalContext asking to pin first; silent when nobody else is working.
#
# Fails open everywhere: no session id, no pin, pin from another repo, missing
# jq, vanished feature directory → exit 0, upstream behaviour unchanged.
#
# Exit is always 0. Denials use hookSpecificOutput.permissionDecision on stdout
# (exit 1 renders as "hook error" and lets the action through — see scope_check.sh).

set -uo pipefail

PIN_DIR="$HOME/.claude/speckit/session"
DEBUG_FLAG="$HOME/.claude/speckit/debug"

input="$(cat)"

command -v jq >/dev/null 2>&1 || {
  printf 'speckit_feature.sh: jq not installed, skipping feature pinning\n' >&2
  exit 0
}

jqr() { printf '%s' "$input" | jq -r "$1" 2>/dev/null || true; }

event="$(jqr '.hook_event_name // empty')"
[[ "$event" == "PreToolUse" ]] || exit 0

session_id="$(jqr '.session_id // empty')"
tool="$(jqr '.tool_name // empty')"
cwd="$(jqr '.cwd // empty')"

if [[ -f "$DEBUG_FLAG" ]]; then
  printf '%s session=%s tool=%s cwd=%s\n' "$(date -u +%FT%TZ)" "$session_id" "$tool" "$cwd" \
    >> "$HOME/.claude/speckit/hook.log" 2>/dev/null || true
fi

[[ -n "$session_id" ]] || exit 0

canonicalize() {
  local p="$1"
  if command -v python3 >/dev/null 2>&1; then
    python3 -c "import os,sys; print(os.path.realpath(sys.argv[1]))" "$p" 2>/dev/null || printf '%s' "$p"
  else
    printf '%s' "$p"
  fi
}

repo_root="$(git -C "${cwd:-$PWD}" rev-parse --show-toplevel 2>/dev/null || true)"
[[ -n "$repo_root" ]] || exit 0
repo_root_canon="$(canonicalize "$repo_root")"

PIN_FILE="$PIN_DIR/$session_id.json"

pin_dir_value=""
pin_feature=""
if [[ -f "$PIN_FILE" ]]; then
  pin_repo="$(jq -r '.repo_root // empty' "$PIN_FILE" 2>/dev/null || true)"
  pin_candidate="$(jq -r '.feature_directory // empty' "$PIN_FILE" 2>/dev/null || true)"
  # A pin belongs to the repo it was set in: the same session can walk into
  # another checkout, where the path would resolve to nothing or — worse — to a
  # same-numbered package of a different project. The ownership check gates the
  # assignment itself, not just pin_dir_value: branch 2b reads pin_feature for a
  # directory that is GONE, so a foreign pin left there denies setup-plan.sh in a
  # repo the pin never named — the opposite of the fail-open promised above.
  if [[ -n "$pin_candidate" && "$(canonicalize "${pin_repo:-$repo_root}")" == "$repo_root_canon" ]]; then
    pin_feature="$pin_candidate"
    [[ -d "$repo_root/$pin_feature" || -d "$pin_feature" ]] && pin_dir_value="$pin_feature"
  fi
fi

deny() {
  jq -cn --arg r "$1" \
    '{hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:"deny",permissionDecisionReason:$r}}'
  exit 0
}

# Persist a feature directory as this session's pin. Written with the same shape
# the Specify CLI uses for feature.json, plus the repo it belongs to.
record_pin() {
  local value="$1" src="$2"
  mkdir -p "$PIN_DIR" 2>/dev/null || return 1
  jq -cn --arg fd "$value" --arg rr "$repo_root" --arg at "$(date -u +%FT%TZ)" --arg src "$src" \
    '{feature_directory:$fd,repo_root:$rr,set_at:$at,source:$src}' > "$PIN_FILE" 2>/dev/null
}

# ---------------------------------------------------------------- Edit / Write

if [[ "$tool" == "Edit" || "$tool" == "Write" || "$tool" == "NotebookEdit" ]]; then
  file_path="$(jqr '.tool_input.file_path // empty')"
  [[ "$file_path" == *".specify/feature.json" ]] || exit 0

  payload="$(jqr '.tool_input.content // .tool_input.new_string // empty')"
  intended="$(printf '%s' "$payload" | sed -n 's/.*"feature_directory"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -1)"
  # Absolute paths are stored relative to the repo, as the CLI does.
  [[ "$intended" == "$repo_root/"* ]] && intended="${intended#"$repo_root/"}"

  if [[ -n "$intended" ]]; then
    if record_pin "$intended" "feature.json write"; then
      deny "Записал $intended как feature ЭТОЙ сессии (~/.claude/speckit/session/$session_id.json). Общий .specify/feature.json не тронут — он один на все параллельные сессии, и правка в нём уводит соседнюю сессию на чужой пакет. Продолжай, указатель уже стоит: скрипты .specify/scripts/bash/* получают SPECIFY_FEATURE_DIRECTORY=$intended автоматически. Сменить — /speckit-use <NNN>."
    fi
    deny "Не удалось записать сессионный указатель ($PIN_FILE). Общий .specify/feature.json всё равно не переписываем — передавай SPECIFY_FEATURE_DIRECTORY=$intended явно."
  fi

  deny "Общий .specify/feature.json переписывать нельзя: он один на все параллельные сессии этого checkout. Пакет сессии задаётся через /speckit-use <NNN> (или прямой записью ~/.claude/speckit/session/$session_id.json)."
fi

# ------------------------------------------------------------------------ Bash

[[ "$tool" == "Bash" ]] || exit 0

cmd="$(jqr '.tool_input.command // empty')"
[[ -n "$cmd" ]] || exit 0

# 1. Writes into feature.json from the shell — only guarded once a pin exists,
#    so an unpinned session keeps behaving exactly as it does today.
#    The one exception is retire: after `git rm` of the package the shared pointer names a directory
#    that no longer exists, and clearing it is exactly the right move. The marker is not a security
#    boundary (any agent can type it) — like the rest of this hook it guards against drift, not malice.
#    `tee` and `rm` are anchored at a word start: unanchored they match inside `confirm`, `perform`,
#    `committee`, and a command that merely mentions feature.json gets denied.
if [[ -n "$pin_dir_value" ]] \
   && printf '%s' "$cmd" | grep -qE '(>>?[[:space:]]*|(^|[[:space:]])(tee|rm)[[:space:]]+(-[a-zA-Z]+[[:space:]]+)*|-i[[:space:]]+)[^|;&]*\.specify/feature\.json'; then
  if printf '%s' "$cmd" | grep -qE '(^|[[:space:]])SPECKIT_RETIRE=1([[:space:]]|$)' \
     && printf '%s' "$cmd" | grep -qE '(rm[[:space:]]|>[[:space:]]*[^|;&]*\.specify/feature\.json|\{\})'; then
    : # retire clears the pointer it just invalidated
  else
    deny "Эта сессия закреплена за $pin_dir_value; .specify/feature.json — общий указатель на весь checkout, и запись в него уводит параллельную сессию на чужой пакет. Нужна другая feature — /speckit-use <NNN>. Очистка при retire: та же команда с префиксом SPECKIT_RETIRE=1."
  fi
fi

# 2. Spec Kit scripts resolve the feature themselves; hand them this session's.
printf '%s' "$cmd" | grep -qE '\.specify/scripts/(bash|sh)/|speckit-gates/scripts/gates\.sh|(^|[[:space:]])gates\.sh([[:space:]]|$)' || exit 0

RETIRE_LEDGER="$repo_root/specs/RETIRED.md"
LEDGER_SH="$HOME/.claude/skills/speckit-retire/scripts/ledger.sh"

# Last event of a number in the retire ledger, empty when the ledger, the script or the number is
# absent. Everything here fails open: a repo that never retired a package sees no change at all.
ledger_state() {
  [[ -f "$RETIRE_LEDGER" && -x "$LEDGER_SH" ]] || return 0
  ( cd "$repo_root" && "$LEDGER_SH" state "$1" 2>/dev/null ) || true
}

# Feature numbers are not this hook's business: get-id issues them (~/.claude/CLAUDE.md, Spec Kit
# command set). The branch that injected `--number` from the ledger was removed on 2026-09-24 — it
# fed the very listing-based number get-id replaces, and since Spec Kit 1.0.4 `/speckit-specify`
# never calls `create-new-feature.sh`, so it no longer fired anyway.

# 2b. A retired package must not come back silently. `setup-plan.sh:36` runs `mkdir -p "$FEATURE_DIR"`
#     unconditionally, so a session still pointing at a removed package resurrects it as an empty
#     shell with one plan.md — which then reads as somebody's unfinished work. `setup-tasks.sh` and
#     `check-prerequisites.sh` create nothing; they are here because resolving a removed package is
#     a mistake either way, and their denial says so instead of borrowing setup-plan's reason.
#     The pin is read here even when its directory is gone: that is precisely the state the check
#     exists for.
if printf '%s' "$cmd" | grep -qE 'setup-plan\.sh|setup-tasks\.sh|check-prerequisites\.sh'; then
  resolved="$pin_feature"
  if [[ -z "$resolved" && -f "$repo_root/.specify/feature.json" ]]; then
    resolved="$(jq -r '.feature_directory // empty' "$repo_root/.specify/feature.json" 2>/dev/null || true)"
    [[ "$resolved" == "$repo_root/"* ]] && resolved="${resolved#"$repo_root/"}"
  fi
  if [[ -n "$resolved" && ! -d "$repo_root/$resolved" ]]; then
    # The key is NNN-slug: two packages may share a number, and the other one's journal rows must
    # not make a live package look retired.
    retired_key="$(printf '%s' "$resolved" | sed -n 's|.*specs/\(0*[0-9][0-9]*-[^/]*\).*|\1|p')"
    if [[ -n "$retired_key" ]]; then
      state="$(ledger_state "$retired_key")"
      if [[ "$state" == "retired" || "$state" == "abandoned" ]]; then
        sha="$( cd "$repo_root" && "$LEDGER_SH" sha "$retired_key" 2>/dev/null || true )"
        printed_num="$retired_key"
        if printf '%s' "$cmd" | grep -q 'setup-plan\.sh'; then
          why="Команда сейчас создала бы каталог заново — setup-plan.sh делает mkdir -p безусловно, и пакет вернулся бы пустой оболочкой."
        else
          why="Команда пошла бы по указателю на снятый пакет и ответила бы про артефакты, которых в дереве нет."
        fi
        deny "Пакет $resolved снят из дерева ($state, sha ${sha:-нет в журнале}). $why Содержимое: /speckit-retire --restore $printed_num. Другая feature: /speckit-use <NNN>."
      fi
    fi
  fi
fi

# Unpinned session, and someone else is holding a different package in this repo
# right now: the shared pointer is exactly as trustworthy as who touched it last,
# so say so once instead of letting the command resolve silently. Quiet when no
# parallel work exists — the nudge is about the collision, not about the pin.
if [[ -z "$pin_dir_value" ]]; then
  rival=""
  if [[ -d "$PIN_DIR" ]]; then
    while IFS= read -r other; do
      [[ -f "$other" ]] || continue
      [[ "$other" == "$PIN_FILE" ]] && continue
      other_repo="$(jq -r '.repo_root // empty' "$other" 2>/dev/null || true)"
      [[ "$(canonicalize "${other_repo:-/nonexistent}")" == "$repo_root_canon" ]] || continue
      other_feature="$(jq -r '.feature_directory // empty' "$other" 2>/dev/null || true)"
      [[ -n "$other_feature" ]] && { rival="$other_feature"; break; }
    done < <(find "$PIN_DIR" -maxdepth 1 -name '*.json' -mtime -1 2>/dev/null)
  fi
  if [[ -n "$rival" ]]; then
    jq -cn --arg r "$rival" '{hookSpecificOutput:{hookEventName:"PreToolUse",additionalContext:("Эта сессия не закреплена за пакетом Spec Kit, а параллельная сессия в этом же репозитории работает над " + $r + ". Команда сейчас пойдёт по общему .specify/feature.json — указателю, который перетирает тот, кто последним запускал скрипты speckit. Прежде чем доверять её выводу, закрепи пакет: skill speckit-use, `~/.claude/skills/speckit-use/scripts/pin.sh set <NNN>`.")}}'
  fi
  exit 0
fi

# Already explicit — an argument the model typed on purpose outranks the pin.
printf '%s' "$cmd" | grep -qE 'SPECIFY_FEATURE_DIRECTORY=|--package[[:space:]=]' && exit 0

shell_quote() {
  local value="$1" q="'\"'\"'"
  printf "'%s'" "${value//\'/$q}"
}

# `export …;` rather than a `VAR=val cmd` prefix: the command may be compound
# (`cd x && script.sh`), where the prefix form assigns to the wrong process.
new_cmd="export SPECIFY_FEATURE_DIRECTORY=$(shell_quote "$pin_dir_value") SPECIFY_FEATURE_NO_PERSIST=1; $cmd"

tool_input="$(printf '%s' "$input" | jq -c '.tool_input' 2>/dev/null)"
[[ -n "$tool_input" && "$tool_input" != "null" ]] || exit 0

jq -cn --argjson ti "$tool_input" --arg c "$new_cmd" \
  '{hookSpecificOutput:{hookEventName:"PreToolUse",updatedInput:($ti + {command:$c})}}'
exit 0
