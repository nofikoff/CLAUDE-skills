# `review_run.py envelope` does not see an answer returned through SubagentHandback

- **Next actor:** us
- **Closes when:** event: `envelope` читает ответ агента из вызова SubagentHandback — `grep -q 'def test_envelope_reads_a_subagent_handback' skills/review2/tests/test_review_run.py`
- **Affects:** skills/review2/scripts/review_run.py · skills/review2/tests/test_review_run.py
- **Filed:** 2026-12-22
- **Source:** quick review 2026-12-22, конверты `reader-1` и `checker-1`

## Context

`final_agent_text()` собирает из транскрипта только блоки `text`. Агент, который вернул ответ вызовом инструмента `SubagentHandback`, текста не оставляет: конверт лежит строкой в `input.message` этого вызова. Команда отвечает «в транскрипте нет ответа агента» и выходит с 2, а `SKILL.md` Step 3 читает exit 2 как негодный ответ и велит вернуть его агенту. Повторный запуск агента не помогает и стоит ещё одного прохода по diff.

Замер 2026-12-22: `final_agent_text()` вернула `None` на обоих транскриптах того прогона. Параллельный quick review в тот же день (Claude Code 2.1.355) получил то же у 9 из 9 агентов `reviewer`, а встроенный `/code-review` ответил обычным текстом и читается. Вызов `SubagentHandback` есть в 48 транскриптах агентов на этой машине (`grep -rl '"name":"SubagentHandback"' ~/.claude/projects --include='agent-*.jsonl' | wc -l`).

Рядом второй дефект той же функции: файл, где весь конверт записан одной строкой JSON, принимается за JSONL, и результат тоже `None`. Обход — развернуть JSON по строкам.

## Action

`final_agent_text()` берёт последний по порядку ответ из двух видов: блок `text` или `input.message` вызова `SubagentHandback`. Файл считается транскриптом, только если в нём есть запись с `message`; иначе это сам ответ.

## Definition of Done

- [ ] тест `test_envelope_reads_a_subagent_handback`: конверт только в вызове инструмента → файл записан, exit 0
- [ ] тест: конверт одной строкой JSON в файле без транскрипта → файл записан, exit 0
