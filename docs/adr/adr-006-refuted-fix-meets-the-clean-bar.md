# ADR-006: A refuted BROKEN on a fix is held to the CLEAN bar

- **Related:** [specs/003-fix-hypothesis-verdicts](../../specs/003-fix-hypothesis-verdicts/spec.md) · [ADR-001](adr-001-deep-review-hypotheses-over-category-finders.md) · [ADR-004](adr-004-review-hypotheses-neutral-checker-both-modes.md)

> Correction 2026-11-09: пакет 003 снят — agreed in 003, retired `5020393`; ссылка Related ведёт в историю git.

## Context

Checker находил остаток исправления (BROKEN), скептик его опровергал, а render превращал гипотезу в INCONCLUSIVE и затем в High `[fix-unconfirmed]` — строку о дефекте, которого скептик не нашёл. На work-admin `042` 2026-10-02 так появились H4 финала, H7 и H8 attempt 2.

## Decision

Evidence скептика при REFUTED по не-security fix-гипотезе проходит ту же функцию, что CLEAN от checker: `file:line`, для runtime-гипотезы — цитата теста; выполнено — CLEAN «по опровержению скептика», иначе — INCONCLUSIVE и прежняя строка «нужен тест».

## Consequences

- Positive: одна планка доказательства для обоих путей к CLEAN, в коде — одна функция `close_clean`; строка остаётся только там, где тест реально нужен.
- Negative: перекос скептика к REFUTED (ADR-004) снова влияет на CLEAN; его ограничивает цитата, а обе позиции остаются в «Гипотезы» → «Спорные» (ADR-001: REFUTED ничего не удаляет).
- Security fix-гипотеза не меняется: строка `[disputed]` и остановка `orchestrate-plan` для человека.
- **Rejected: Low-строка «не подтверждено» вне счёта C/H.** R3 attempt 1 берёт всю таблицу, implementer получает строку, которую нечем закрыть, и шум повторяется каждый раунд.
- **Rejected: только запись в «Гипотезы», без строки.** У runtime-исправления, чей BROKEN опровергнут, пропадает требование теста, даже если тест исправления никто не процитировал.
