# ADR-053: The revision counts a package as finished by gate implement; in-branch decides only when implement is UNKNOWN

- **Affects:** skills/speckit-revision/scripts/revision.py · skills/speckit-gates/scripts/gates.sh · skills/speckit-retire/scripts/gates.sh · skills/speckit-retire/scripts/ledger.sh
- **Related:** [ADR-052](adr-052-revision-own-skill-two-phases.md)

## Context

Строка `ready-to-dissolve` нужна только для законченной работы. Оба сигнала уже вычисляют соседние скрипты: `gate:implement` у `/speckit-gates` и `gate:in-branch` у `/speckit-retire`. В `~/.claude` код идёт прямо в `main`, поэтому `in-branch` проходит с первым commit шага (agreed in 017, retired `6d855aa`).

## Decision

Журнал читается одним `ledger.sh states`; пакет без терминального события получает `gates.sh status`, и только при `implement UNKNOWN` — `gates.sh dissolve --only in-branch`; пробы идут параллельно по пакетам, и решают строки `gate:<имя> status:<STATE>`, а не коды выхода.

## Consequences

- Positive: у ревизии нет второго разбора trailer `Spec:` и Session Map, поэтому она не расходится с gate.
- Negative / trade-offs: формат строки `gate:` двух соседних скриптов стал контрактом ревизии.
- **Rejected: `in-branch PASS` или `implement OK` на равных.** Там, где код идёт прямо в ветку интеграции, пакет посреди прогона `/orchestrate-plan` попал бы в `ready-to-dissolve` (`/speckit-analyze` 2026-11-08, F2).
- **Rejected: свой разбор trailer `Spec:` и Session Map в `revision.py`.** Второй разбор разошёлся бы с gate на первом же их изменении.
- **Rejected: последовательные пробы всех сигналов по каждому пакету.** Замер 2026-11-08 на `~/.claude`: ~15 с на 12 пакетах и ~37 с на 30 (`gates.sh status` ~0,47 с, `gates.sh dissolve` ~0,78 с на пакет) при бюджете ревизии 10 с.
