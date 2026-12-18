# ADR-010: A verdict word outside the role's set refuses the render

- **Affects:** skills/review2/scripts/review_run.py · skills/review2/references/hypotheses.md
- **Related:** [specs/003-fix-hypothesis-verdicts](../../specs/003-fix-hypothesis-verdicts/spec.md)

> Correction 2026-11-09: пакет 003 снят — agreed in 003, retired `5020393`; ссылка Related ведёт в историю git.

## Context

Render сравнивал вердикт checker со словами `CLEAN`/`BROKEN`/`INCONCLUSIVE` буквально. Вердикт `Clean` или `PASS` по fix-гипотезе не попадал ни в одну ветку переходов: ни строки, ни записи в «Покрытие», ни требования теста — исправление молча принималось (находка `silent-failure-1:S1` `/review2-full deep` 2026-10-03).

## Decision

Вердикт checker и скептика нормализуется (`strip`, верхний регистр); слово вне набора роли или запись без вердикта отклоняют сборку с id и значением.

## Consequences

- Positive: регистр, в котором пишет агент, больше не меняет итог; неизвестное слово видно как отказ, а не как потерянная строка.
- Negative: envelope со словом вне набора возвращается агенту — прогон стоит на одном пере-запросе дольше.
- **Rejected: приводить неизвестный вердикт к UNCHECKED.** Ошибка агента молча превращается в строку `[fix-unconfirmed]`, которую цикл закрывает тестом на дефект, которого никто не проверял; для severity то же правило уже записано как отказ (FR-009).
