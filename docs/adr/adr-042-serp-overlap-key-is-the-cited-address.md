# ADR-042: The overlap key of a result is its address as the results page cites it

- **Affects:** skills/seo/scripts/serp_file.py · skills/seo/scripts/serp_collect.js
- **Related:** [ADR-041](adr-041-seo-clusters-by-reading-overlap-for-disputed-pairs.md)

## Context

Пересечение TOP10 двух запросов (ADR-041) сравнивает адреса результатов. Измерено 2026-10-11: `href` результата — `/goto?url=<шифр>`, `ping` несёт тот же шифр, и ни один атрибут блока результата не содержит хост сайта; виден только `cite` (agreed in 008, retired `b20f226`).

## Decision

Ключ пересечения — нормализованный `display_url`, то есть `cite` дословно: нижний регистр, без `https://` и `www.`, « › » заменено на `/`, `…` на месте обрезки; `cite`, который не адрес, даёт ключ `title:<заголовок>`.

## Consequences

- Negative / trade-offs: `cite` усечён («https://www.example.org › s...»), и одна страница в двух выдачах подписана по-разному. Поэтому `serp_file.same` считает `…` любым продолжением того же хоста и пути (поправка по приёмке example.com 2026-10-11).
- Follow-ups: режиму `positions` может понадобиться полный адрес — вопрос решается там.
- **Rejected: раскрывать `/goto` запросом.** Отдельный запрос к Google на каждый результат, до десяти обращений на загрузку сверх малого объёма (ADR-040).
- **Rejected: сравнивать только хосты.** Википедия и агрегаторы стоят в выдаче почти любого запроса и дают ложное пересечение.
