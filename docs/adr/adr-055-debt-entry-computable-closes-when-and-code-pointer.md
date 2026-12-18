# ADR-055: A debt entry states a computable Closes when and Affects; a one-line pointer marks its code site

- **Affects:** skills/docs-for-agents/scripts/techdebt_header.py · skills/docs-for-agents/scripts/adr_affects.py · skills/docs-for-agents/scripts/docs-doctor.py · skills/docs-for-agents/templates/techdebt-template.md · skills/docs-for-agents/SKILL.md
- **Related:** [ADR-008](adr-008-adr-selection-by-affects-globs.md) · [ADR-054](adr-054-revision-checks-run-only-in-own-repo.md)

## Context

Условие закрытия долга было прозой («проверяется на первом deep больше 20 source-файлов»). Ни один скрипт его не проверял, и ревизия видела бы только возраст долга. Агент читает код, а не `docs/techdebt/` (agreed in 017, retired `6d855aa`).

## Decision

Шапка открытой записи несёт ровно одну строку `Closes when` вида `after:` / `event:` / `measure:` / `decision:` (наступило — событие пакета в журнале или exit 0 команды) и `Affects` в грамматике ADR, `none` для долга без путей; долг, привязанный к месту кода, получает там однострочный указатель `techdebt: docs/techdebt/<file>.md`.

## Consequences

- Positive: ревизия и docs-doctor читают шапку одним разбором — `techdebt_header.py` и `adr_affects.parse_header_affects`.
- Negative / trade-offs: `none` — третье состояние поля, которое ADR-008 для ADR отверг (`Affects: repo`). У ADR строки может не быть, а у долга она обязательна (docs-doctor §7), и `none` отличает «путей нет» от «не размечено».
- **Rejected: перенос долга целиком в комментарии кода.** Не каждый долг привязан к коду (срок у поставщика, замер выдачи SEO). `Next actor` и Definition of Done не помещаются в одну строку, а россыпь комментариев не даёт списка, который сортируется по возрасту.
- **Rejected: условие закрытия свободной прозой.** Скрипт его не вычислит; ожидание чужого решения выражает вид `decision:`.
- **Rejected: у `measure:` отдельное поле порога с оператором.** Второй мини-язык ради того, что команда уже умеет (`test "$(…)" -ge 20`).
- **Rejected: указатель `TODO(techdebt-slug)`.** slug меняется реже пути, но без пути агент не откроет запись одним шагом.
