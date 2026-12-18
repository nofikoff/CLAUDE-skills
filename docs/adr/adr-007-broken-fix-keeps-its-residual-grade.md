# ADR-007: An incomplete fix carries the grade of what is left of it

- **Related:** [specs/003-fix-hypothesis-verdicts](../../specs/003-fix-hypothesis-verdicts/spec.md)

> Correction 2026-11-09: пакет 003 снят — agreed in 003, retired `5020393`; ссылка Related ведёт в историю git.

## Context

BROKEN по fix-гипотезе, подтверждённый скептиком, render всегда поднимал до High. На work-admin `042` 2026-10-02 H1 и H2 — одна непереписанная фраза и одно предложение доменного документа, оба Low по оценке checker и скептика — стали двумя High, которые блокировали сходимость цикла исправлений.

## Decision

Строка BROKEN по fix-гипотезе получает severity скептика, иначе checker, без подъёма, и метку `[fix-broken]` вместо `[fix-unconfirmed]`; у security-гипотезы — не ниже High.

## Consequences

- Positive: `[fix-unconfirmed]` теперь значит ровно «нужен тест»; Low-остаток исправляется в R3 attempt 1 и не держит attempts ≥ 2.
- Negative: остаток, который почти не сдвинулся, может быть недооценён дважды — checker и скептиком; оценка severity и так поручена скептику (`verify.md`).
- Security-остаток не опускается ниже High: остановка R2 срабатывает только на C/H-строке с `[security]`, и остаток ниже прошёл бы мимо человека.
- **Rejected: всегда High.** Любой остаток, вплоть до одной формулировки, блокирует сходимость цикла.
- **Rejected: High, если исходная находка была C/H.** Seed `prev-finding` по построению берётся только из C/H-строк, так что на деле это «всегда High»; у `prev-claim` и `fix-commit` исходной severity нет вовсе.
