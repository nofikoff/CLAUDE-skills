#!/usr/bin/env bash
# Prints the current Claude Code session: id, title, transcript path, Spec Kit pin.
# The id comes from CLAUDE_CODE_SESSION_ID, which Claude Code exports into every Bash call.
set -euo pipefail

id="${CLAUDE_CODE_SESSION_ID:-}"
if [[ -z "$id" ]]; then
    echo "CLAUDE_CODE_SESSION_ID пуст — скрипт запущен не из сессии Claude Code" >&2
    exit 1
fi

# The project directory name is derived from cwd, so look the transcript up by id instead of rebuilding it.
transcript="$(find "$HOME/.claude/projects" -maxdepth 2 -name "$id.jsonl" -print -quit 2>/dev/null || true)"

title=""
title_kind=""
if [[ -n "$transcript" ]] && command -v jq >/dev/null 2>&1; then
    # A title set by hand wins over the generated one; the last record of each kind is the current one.
    title="$(jq -r 'select(.type == "custom-title") | .customTitle // empty' "$transcript" 2>/dev/null | tail -1)"
    title_kind="задано вручную"
    if [[ -z "$title" ]]; then
        title="$(jq -r 'select(.type == "ai-title") | .aiTitle // empty' "$transcript" 2>/dev/null | tail -1)"
        title_kind="сгенерировано"
    fi
fi

echo "session id:  $id"
if [[ -n "$title" ]]; then
    echo "название:    $title ($title_kind)"
else
    echo "название:    — (в транскрипте нет, или нет jq)"
fi
echo "транскрипт:  ${transcript:-— (не найден в ~/.claude/projects)}"
echo "resume:      claude --resume $id"

pin_file="$HOME/.claude/speckit/session/$id.json"
if [[ -f "$pin_file" ]] && command -v jq >/dev/null 2>&1; then
    echo "spec pin:    $(jq -r '.feature_directory // .package // "—"' "$pin_file")"
else
    echo "spec pin:    —"
fi
