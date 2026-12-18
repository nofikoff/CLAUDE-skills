# ADR-009: A security row the human stop must see is never graded below High

- **Affects:** skills/review2/scripts/review_run.py · skills/review2/references/hypotheses.md
- **Related:** [specs/003-fix-hypothesis-verdicts](../../specs/003-fix-hypothesis-verdicts/spec.md) · [ADR-007](adr-007-broken-fix-keeps-its-residual-grade.md)

> Correction 2026-11-09: пакет 003 снят — agreed in 003, retired `5020393`; ссылка Related ведёт в историю git.

## Context

`/orchestrate-plan` R2 останавливает цикл для человека только на строке Critical/High с `[security]`. Пол High стоял лишь у остатка security fix-гипотезы (ADR-007): скептик, переоценивший security-находку или security-гипотезу до Low, проводил строку мимо остановки — находка `security-1:S1` `/review2-full deep` 2026-10-03.

## Decision

Строка security-гипотезы и security-находка, которая была Critical/High до переоценки (скептик, `decisions.severity`, синоним), получают severity не ниже High — до порога confidence; исходная Medium/Low автора находки остаётся.

## Consequences

- Positive: ни одна переоценка не уводит security-строку из-под остановки R2, в том числе через порог confidence deep/final.
- Negative: переоценку скептика у security-строки пол перекрывает, хотя оценка severity поручена скептику (`verify.md`); `decisions.severity`, понизивший находку до прохода скептика, даёт отказ «без скептика», и сессия отправляет скептика.
- **Rejected: отказ сборки на security-строке ниже High.** Переоценка скептика — законный вход, а не дефект envelope; отказ остановил бы цикл без причины.
- **Rejected: пол для любой строки `[security]`.** Агент Security помечает так каждую свою находку: любая его Low останавливала бы цикл, а Medium/Low скептика не проходят, и поднятая строка упиралась бы в отказ «без скептика».
