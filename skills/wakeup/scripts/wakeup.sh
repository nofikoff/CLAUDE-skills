#!/usr/bin/env bash
# Prints the sessions /sleep saved for the current project as resume commands.
# Contract with sleep.sh: lines "[cd <dir> && ]claude --resume <uuid>" in the file, each optionally preceded by "# <label>".
set -euo pipefail

if common="$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null)"; then
    root="$(dirname "$common")"
else
    root="$PWD"
fi

dir="$root/docs/_local"
file="$dir/open-sessions.md"
# Snapshots written before /sleep existed carry a date prefix; take the newest one.
[[ -f "$file" ]] || file="$(ls -t "$dir"/*-open-sessions.md 2>/dev/null | head -1 || true)"
if [[ -z "$file" || ! -f "$file" ]]; then
    echo "сохранённых сессий нет: $dir/open-sessions.md не найден — сначала /sleep" >&2
    exit 1
fi

# Session ids that are running right now — resuming one of them a second time forks the conversation.
live=" "
shopt -s nullglob
for f in "$HOME/.claude/sessions"/*.json; do
    pid="$(basename "$f" .json)"
    kill -0 "$pid" 2>/dev/null || continue
    live+="$(jq -r '.sessionId // empty' "$f" 2>/dev/null) "
done

uuid='[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'
echo "# из ${file#"$root/"}, $(grep -m1 -oE 'Сохранено [^.]*' "$file" || stat -f 'изменён %Sm' "$file")"
label=""
count=0
while IFS= read -r line; do
    if [[ "$line" =~ ^#\ (.+)$ ]]; then
        label="${BASH_REMATCH[1]}"
        continue
    fi
    # A label belongs only to the command right after it, not to a markdown heading further up.
    [[ "$line" =~ (cd\ ([^&]+[^\ &])\ +\&\&\ +)?claude\ --resume\ ($uuid) ]] || { label=""; continue; }
    cd_dir="${BASH_REMATCH[2]}"
    id="${BASH_REMATCH[3]}"
    cmd="claude --resume $id --dangerously-skip-permissions"
    [[ -n "$cd_dir" && "$cd_dir" != "$root" ]] && cmd="cd $cd_dir && $cmd"
    echo
    [[ -n "$label" ]] && echo "# $label"
    if [[ "$live" == *" $id "* ]]; then
        echo "# уже запущена: $cmd"
    else
        echo "$cmd"
    fi
    label=""
    count=$((count + 1))
done <"$file"

(( count > 0 )) || { echo "в $file нет строк claude --resume" >&2; exit 1; }
