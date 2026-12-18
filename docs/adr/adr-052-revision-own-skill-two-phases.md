# ADR-052: The pre-spec revision is its own skill, run in two phases around the package number

- **Affects:** skills/speckit-revision/SKILL.md · skills/speckit-specify/SKILL.md · skills/speckit-gates/scripts/gates.sh
- **Related:** [ADR-053](adr-053-revision-package-finished-by-implement-gate.md) · [ADR-054](adr-054-revision-checks-run-only-in-own-repo.md) · [ADR-055](adr-055-debt-entry-computable-closes-when-and-code-pointer.md)

## Context

Новые пакеты заводились быстрее, чем закрывались старые: 2026-11-08 в `~/.claude` было 10 открытых долгов (старейший с 2026-09-15) и 10 живых пакетов. Автор думает о scope перед новой spec, поэтому ревизия там дешевле всего. Ревизия читает журнал `/speckit-retire`, записи долга `/docs-for-agents` и вывод `/speckit-gates` (agreed in 017, retired `6d855aa`).

## Decision

Ревизия — скилл `/speckit-revision`: `/speckit-specify` собирает решения до номера (шаг 0b) и применяет их после записанного `spec.md` (шаг 7b); блокирует только отсутствие строки `- Revision` в `## Clarifications`, а отсрочку пишет на сам объект.

## Consequences

- Positive: отказ от фичи на шаге 0b не тратит номер, а прерванная ревизия ничего не записала.
- Negative / trade-offs: шаги 0b и 7b — локальная дельта скилла Spec Kit, её переносят при обновлении. Строка ревизии живёт в разделе clarify, поэтому gate `clarify` требует `- Q:` или `- Skipped`, а не заголовок.
- **Rejected: скрипт внутри `skills/speckit-specify/`.** Это файл upstream с локальными дельтами, и второй скрипт там увеличил бы перенос при обновлении Spec Kit.
- **Rejected: скрипт внутри `skills/speckit-retire/`.** Ревизия шире retire: туда попал бы разбор долга.
- **Rejected: ревизия одной фазой.** До номера строку некуда записать: шаг 7 переписывает `spec.md` целиком. После номера отказ от фичи тратит номер get-id.
- **Rejected: раздел `## Revision` в spec.** Шаблон spec не допускает новых `##` вне своей структуры, а Clarifications и так единственный раздел решений автора.
- **Rejected: не создавать пакет, пока строки таблицы не закрыты.** Решение по строке принадлежит автору: отказ с причиной и датой записывается, и создание идёт дальше (решение автора 2026-11-08).
- **Rejected: журнал ревизий `specs/REVISIONS.md`.** Второй журнал рядом с `RETIRED.md`. Отсрочку на самом объекте видит любая следующая ревизия, даже когда пакет, на ревизии которого её дали, уже растворён.
- **Rejected: событие `postponed` в `specs/RETIRED.md`.** Журнал описывает жизненный цикл пакета, и правило «состояние — последнее событие» сломалось бы.
