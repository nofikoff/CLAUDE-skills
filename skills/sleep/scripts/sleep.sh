#!/usr/bin/env bash
# Saves the live Claude Code sessions of the current project into docs/_local/open-sessions.md,
# replacing any earlier snapshot. /wakeup reads the commands block of that file back.
set -euo pipefail

command -v jq >/dev/null 2>&1 || { echo "нужен jq" >&2; exit 1; }

# Main checkout root even when called from a worktree, so worktree sessions land in the same file.
if common="$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null)"; then
    root="$(dirname "$common")"
else
    root="$PWD"
fi

registry="$HOME/.claude/sessions"
out_dir="$root/docs/_local"
out="$out_dir/open-sessions.md"
self="${CLAUDE_CODE_SESSION_ID:-}"
# Not a tab: tab is IFS whitespace, so an empty field would collapse and shift the rest.
US=$'\x1f'

title_of() {
    local transcript
    transcript="$(find "$HOME/.claude/projects" -maxdepth 2 -name "$1.jsonl" -print -quit 2>/dev/null || true)"
    [[ -n "$transcript" ]] || return 0
    # grep first: transcripts run to tens of MB, and only the title records are needed.
    local t
    t="$(grep -F '"type":"custom-title"' "$transcript" 2>/dev/null | jq -r '.customTitle // empty' 2>/dev/null | tail -1 || true)"
    [[ -n "$t" ]] || t="$(grep -F '"type":"ai-title"' "$transcript" 2>/dev/null | jq -r '.aiTitle // empty' 2>/dev/null | tail -1 || true)"
    printf '%s' "$t"
}

rows=()
shopt -s nullglob
for f in "$registry"/*.json; do
    pid="$(basename "$f" .json)"
    # The registry keeps files of crashed processes; only a live pid is a session to restore.
    kill -0 "$pid" 2>/dev/null || continue
    IFS="$US" read -r id cwd name kind < <(jq -r --arg us "$US" '[.sessionId, .cwd, (.name // ""), (.kind // "")] | join($us)' "$f") || continue
    [[ -n "$id" && ( "$cwd" == "$root" || "$cwd" == "$root/"* ) ]] || continue
    rows+=("$id$US$cwd$US$name$US$kind")
done

if (( ${#rows[@]} == 0 )); then
    echo "живых сессий в $root не найдено, $out не тронут" >&2
    exit 1
fi

mkdir -p "$out_dir"
# Earlier snapshots under a dated name are superseded by this one.
for old in "$out_dir"/*-open-sessions.md; do rm -f "$old"; done

{
    echo "# Open Claude Code sessions"
    echo
    echo "Сохранено $(date '+%Y-%m-%d %H:%M %Z') командой \`/sleep\`. Корень проекта: \`$root\`. Открыть: \`/wakeup\`."
    echo
    echo "| Имя | Session id | Тип | Тема | Каталог |"
    echo "|---|---|---|---|---|"
    for r in "${rows[@]}"; do
        IFS="$US" read -r id cwd name kind <<<"$r"
        title="$(title_of "$id" | tr '|' '/')"
        mark=""; [[ "$id" == "$self" ]] && mark=" (сохраняла)"
        rel="${cwd#"$root"}"; rel="${rel#/}"
        echo "| \`$name\`$mark | \`$id\` | $kind | ${title:-—} | \`${rel:-.}\` |"
    done
    echo
    echo '```sh'
    for r in "${rows[@]}"; do
        IFS="$US" read -r id cwd name kind <<<"$r"
        title="$(title_of "$id")"
        [[ "$title" == "$name" ]] && title=""
        echo "# $name${title:+ — $title}"
        if [[ "$cwd" == "$root" ]]; then
            echo "claude --resume $id"
        else
            # --resume looks the transcript up under the cwd's project dir, so a worktree session needs its own cwd.
            echo "cd $cwd && claude --resume $id"
        fi
    done
    echo '```'
} >"$out"

echo "сохранено: $out (${#rows[@]})"
cat "$out"

if git -C "$root" rev-parse --git-dir >/dev/null 2>&1 && ! git -C "$root" check-ignore -q "$out"; then
    echo "ВНИМАНИЕ: $out не в .gitignore" >&2
fi
