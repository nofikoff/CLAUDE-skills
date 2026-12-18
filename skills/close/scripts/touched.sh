#!/usr/bin/env bash
# Lists the files THIS Claude Code session (and its subagents) wrote through Edit/Write/NotebookEdit,
# grouped by git repository, with each file's current status and the commits made since the session began.
# git status alone cannot answer this: parallel sessions share one checkout.
# Written for macOS bash 3.2: no associative arrays, and no `| head` under pipefail (SIGPIPE → exit 141).
# Usage: touched.sh [session-id]   (default: CLAUDE_CODE_SESSION_ID)
set -euo pipefail

id="${1:-${CLAUDE_CODE_SESSION_ID:-}}"
[[ -n "$id" ]] || { echo "нет session id: CLAUDE_CODE_SESSION_ID пуст и аргумент не передан" >&2; exit 1; }
command -v jq >/dev/null || { echo "нужен jq" >&2; exit 1; }

transcript="$(find "$HOME/.claude/projects" -maxdepth 2 -name "$id.jsonl" 2>/dev/null | awk 'NR==1')"
[[ -n "$transcript" ]] || { echo "transcript $id.jsonl не найден в ~/.claude/projects" >&2; exit 1; }

started="$(jq -rn 'first(inputs | select(.timestamp != null) | .timestamp) // empty' "$transcript")"
sources=("$transcript")
subdir="${transcript%.jsonl}/subagents"
if [[ -d "$subdir" ]]; then
    while IFS= read -r f; do sources+=("$f"); done < <(find "$subdir" -name '*.jsonl')
fi

echo "session:    $id"
echo "started:    $started"
echo "transcript: $transcript"
echo "subagents:  $(( ${#sources[@]} - 1 ))"

paths="$(jq -r 'select(.type == "assistant") | .message.content[]?
    | select(.type == "tool_use" and (.name == "Edit" or .name == "Write" or .name == "NotebookEdit"))
    | .input.file_path // .input.notebook_path // empty' "${sources[@]}" 2>/dev/null | sort -u)"

if [[ -z "$paths" ]]; then
    echo
    echo "сессия не писала файлов через Edit/Write"
    exit 0
fi

# "<toplevel>\x1f<path>" per file, empty toplevel for files outside any repository; a deleted file
# is resolved through its parent directory, which usually survives. Not a tab: whitespace in IFS
# collapses the empty first field, and the path then lands in `top`.
pairs="$(while IFS= read -r p; do
    dir="$(dirname "$p")"
    while [[ ! -d "$dir" && "$dir" != "/" ]]; do dir="$(dirname "$dir")"; done
    top="$(git -C "$dir" rev-parse --show-toplevel 2>/dev/null || true)"
    printf '%s\037%s\n' "$top" "$p"
done <<< "$paths" | sort)"

current=""
while IFS=$'\037' read -r top p; do
    [[ -n "$top" ]] || continue
    if [[ "$top" != "$current" ]]; then
        current="$top"
        echo
        echo "repo $top  (branch $(git -C "$top" branch --show-current 2>/dev/null || echo '?'))"
    fi
    rel="${p#"$top"/}"
    if git -C "$top" check-ignore -q -- "$rel" 2>/dev/null; then
        st="!!"
    else
        st="$(git -C "$top" status --porcelain -- "$rel" 2>/dev/null | awk 'NR==1 { print substr($0, 1, 2) }')"
        [[ -n "$st" ]] || st="--"
    fi
    commits=""
    [[ -n "$started" ]] && commits="$(git -C "$top" log --since="$started" --format=%h -- "$rel" 2>/dev/null | paste -sd' ' -)"
    printf '  %s  %s%s\n' "$st" "$rel" "${commits:+  [коммиты после старта: $commits]}"
done <<< "$pairs"

outside="$(awk -F'\037' '$1 == "" { print "  " $2 }' <<< "$pairs")"
if [[ -n "$outside" ]]; then
    echo
    echo "вне git:"
    echo "$outside"
fi

echo
echo "статус: '--' чисто, '!!' в .gitignore, остальное — git status --porcelain"
