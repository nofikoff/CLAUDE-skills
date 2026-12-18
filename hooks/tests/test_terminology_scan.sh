#!/usr/bin/env bash
# Table test for hooks/terminology_scan.py: `bash hooks/tests/test_terminology_scan.sh`.
# Runs under a throwaway HOME, so the real ~/.claude/terminology-scan/ is never touched.

set -uo pipefail

hook="$(cd "$(dirname "$0")/.." && pwd)/terminology_scan.py"
tmp_home="$(mktemp -d)"
trap 'rm -rf "$tmp_home"' EXIT
export HOME="$tmp_home"
state="$HOME/.claude/terminology-scan"
pass=0
fail=0

report() {
  if [[ "$2" == "$3" ]]; then
    pass=$((pass + 1))
  else
    fail=$((fail + 1))
    printf 'FAIL [%s] expected %s, got %s\n' "$1" "$2" "$3"
  fi
}

run() { printf '%s' "$1" | python3 -I "$hook"; }

stop()   { run "$(jq -n --arg s "$1" --arg t "$2" '{hook_event_name:"Stop", session_id:$s, cwd:"/x", stop_hook_active:false, last_assistant_message:$t}')"; }
prompt() { run "$(jq -n --arg s "$1" '{hook_event_name:"UserPromptSubmit", session_id:$s, prompt:"дальше"}')"; }
# post <path>: a Write whose content is the file as it now is on disk.
post()   { run "$(jq -n --arg p "$1" --rawfile c "$1" '{hook_event_name:"PostToolUse", session_id:"s", tool_name:"Write", tool_input:{file_path:$p, content:$c}}' 2>/dev/null || jq -n --arg p "$1" '{hook_event_name:"PostToolUse", session_id:"s", tool_name:"Write", tool_input:{file_path:$p}}')"; }
# edit <path> <new_string>: an Edit that added new_string (already present in the file).
edit()   { run "$(jq -n --arg p "$1" --arg n "$2" '{hook_event_name:"PostToolUse", session_id:"s", tool_name:"Edit", tool_input:{file_path:$p, old_string:"x", new_string:$n}}')"; }
log_lines() { [[ -f "$state/log.jsonl" ]] && wc -l < "$state/log.jsonl" | tr -d ' ' || echo 0; }

# --- Stop → pending → next prompt ---------------------------------------------------------------
out="$(stop s1 'Проверил skill'"'"'а и сделал деплой на staging.')"
report "stop is silent" "" "$out"
report "stop writes pending" "yes" "$([[ -f "$state/pending/s1.json" ]] && echo yes || echo no)"
report "stop logs the reply" "1" "$(log_lines)"

out="$(prompt s1)"
report "prompt carries latin_inflected" "yes" "$([[ "$out" == *"skill'а"* ]] && echo yes || echo no)"
report "prompt carries transliteration" "yes" "$([[ "$out" == *"деплой"* ]] && echo yes || echo no)"
report "prompt is additionalContext" "UserPromptSubmit" "$(printf '%s' "$out" | jq -r '.hookSpecificOutput.hookEventName')"
report "pending dropped after prompt" "no" "$([[ -f "$state/pending/s1.json" ]] && echo yes || echo no)"
report "second prompt is silent" "" "$(prompt s1)"
report "other session sees nothing" "" "$(stop s2 'Чистый ответ без нарушений.'; prompt s2)"
report "clean reply is logged, not pending" "2|no" "$(log_lines)|$([[ -f "$state/pending/s2.json" ]] && echo yes || echo no)"
stop s3 'Plain English reply, no Russian at all.' >/dev/null
report "english reply is not logged" "2" "$(log_lines)"

# --- what the scan must not flag ----------------------------------------------------------------
stop s4 'Правило запрещает «деплой» и «push-ит», а в коде `merge-ится` и ```
билд ручка
``` — выручка, master и мастерская.' >/dev/null
report "quotes, code, legit words pass" "no" "$([[ -f "$state/pending/s4.json" ]] && echo yes || echo no)"
stop s5 'Этот endpoint работает; см. https://example.com/push-ит' >/dev/null
report "url passes" "no" "$([[ -f "$state/pending/s5.json" ]] && echo yes || echo no)"
stop s6 'Отчёт: витрина обновилась, сборка доедет к вечеру.' >/dev/null
report "slang is caught" "yes" "$([[ "$(prompt s6)" == *"витрина"*"доедет"* ]] && echo yes || echo no)"
stop s7 'Нужен QR-код, SSH-ключ и unit-тест для PHP-кода, плюс API-ключ в dev-базе.' >/dev/null
report "latin + hyphen + russian noun passes" "no" "$([[ -f "$state/pending/s7.json" ]] && echo yes || echo no)"
stop s8 'Скрипт push-ит в main, ветка merge-ится, а у iOS-а свой цикл.' >/dev/null
out="$(prompt s8)"
report "hyphen + ending is caught" "yes|yes|yes" "$([[ "$out" == *"push-ит"* ]] && echo yes || echo no)|$([[ "$out" == *"merge-ится"* ]] && echo yes || echo no)|$([[ "$out" == *"iOS-а"* ]] && echo yes || echo no)"
stop s9 'Первый ответ: деплой.' >/dev/null
stop s9 'Второй ответ без промпта: витрина.' >/dev/null
out="$(prompt s9)"
report "stops without a prompt merge" "yes|yes" "$([[ "$out" == *"деплой"* ]] && echo yes || echo no)|$([[ "$out" == *"витрина"* ]] && echo yes || echo no)"
report "log carries permission_mode key" "yes" "$(tail -1 "$state/log.jsonl" | jq -e 'has("permission_mode")' >/dev/null && echo yes || echo no)"

# --- PostToolUse on files -----------------------------------------------------------------------
mkdir -p "$tmp_home/repo/docs" "$HOME/.claude/rules"
printf '# Title\n\nВыгрузка доедет до сервера.\n' > "$tmp_home/repo/docs/note.md"
out="$(post "$tmp_home/repo/docs/note.md")"
report "md hit with line number" "yes" "$([[ "$out" == *"строка 3: доедет"* ]] && echo yes || echo no)"
report "md hit is PostToolUse context" "PostToolUse" "$(printf '%s' "$out" | jq -r '.hookSpecificOutput.hookEventName')"

printf '<p>Новый дашборд</p>\n<code>деплой</code>\n<pre>билд</pre>\n' > "$tmp_home/repo/docs/page.html"
out="$(post "$tmp_home/repo/docs/page.html")"
report "html flags prose only" "yes|no|no" "$([[ "$out" == *"дашборд"* ]] && echo yes || echo no)|$([[ "$out" == *"деплой"* ]] && echo yes || echo no)|$([[ "$out" == *"билд"* ]] && echo yes || echo no)"

printf 'Запрещено: «деплой», `ручка`.\n' > "$HOME/.claude/rules/style.md"
report "rules quoting in «» and backticks is clean" "" "$(post "$HOME/.claude/rules/style.md")"
printf 'Сделали деплой.\n' > "$HOME/.claude/rules/bad.md"
report "rules are scanned" "yes" "$([[ "$(post "$HOME/.claude/rules/bad.md")" == *"деплой"* ]] && echo yes || echo no)"
mkdir -p "$HOME/.claude/docs/_local/rules-audit"
printf 'Цитата из transcript: деплой.\n' > "$HOME/.claude/docs/_local/rules-audit/q.md"
report "audit data dir is skipped" "" "$(post "$HOME/.claude/docs/_local/rules-audit/q.md")"

# Edit reports only what it added, with the line it landed on.
printf '# ADR\n\nСтарый текст: checker'"'"'ов.\n\nНовая строка про деплой.\n' > "$tmp_home/repo/docs/adr.md"
out="$(edit "$tmp_home/repo/docs/adr.md" 'Новая строка про деплой.')"
report "edit flags added text at its line" "yes" "$([[ "$out" == *"строка 5: деплой"* ]] && echo yes || echo no)"
report "edit ignores pre-existing text" "no" "$([[ "$out" == *"checker"* ]] && echo yes || echo no)"
report "clean edit on a dirty file is silent" "" "$(edit "$tmp_home/repo/docs/adr.md" '# ADR')"
out="$(edit "$tmp_home/repo/docs/adr.md" 'Текст, которого нет в файле: деплой.')"
report "edit text not found → no line number" "yes" "$([[ "$out" == *"в новом тексте: деплой"* ]] && echo yes || echo no)"
printf 'деплой = 1\n' > "$tmp_home/repo/x.py"
report "non-doc file is skipped" "" "$(post "$tmp_home/repo/x.py")"
printf 'Всё чисто, deploy прошёл.\n' > "$tmp_home/repo/docs/clean.md"
report "clean md is silent" "" "$(post "$tmp_home/repo/docs/clean.md")"
report "missing file is silent" "" "$(post "$tmp_home/repo/docs/nope.md")"

# --- fail open ----------------------------------------------------------------------------------
out="$(printf 'not json' | python3 -I "$hook")"; code=$?
report "garbage stdin → exit 0, silent" "0|" "$code|$out"
out="$(run '{"hook_event_name":"SessionStart"}')"; code=$?
report "unknown event → exit 0, silent" "0|" "$code|$out"

printf '%d passed, %d failed\n' "$pass" "$fail"
[[ "$fail" == 0 ]]
