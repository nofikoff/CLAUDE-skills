# ADR-001: Hypotheses are added on top of category finders; the deep line-up changes only by calibration

- **Related:** [specs/002-hypothesis-driven-review](../../specs/002-hypothesis-driven-review/spec.md) · [ADR-002](adr-002-review-routing-static-table-no-llm-planner.md)

> Correction 2026-09-26: пакет 002 снят — agreed in 002, retired `11b617b`; ссылка Related ведёт в историю git. Где проверяют гипотезы — [ADR-004](adr-004-review-hypotheses-neutral-checker-both-modes.md).

## Context

Дефект порядка middleware на ветке work-backend `TASK-1796-030-cookies-parser` @ `2a72f90a5` review коллеги нашёл через гипотезу сценарного вида и сильную модель над кодом фреймворка. Старый `/review2-full deep` на том же коммите нашёл его тоже ($25,29), но не finder'ом: четыре finders на sonnet прочитали объявление и сочли порядок верным, а дефект вытащил скептик на opus, проверявший утверждение комментария.

## Decision

Гипотезы с проверяющим на `strong`-модели добавляются в quick и deep поверх текущих 12 finders; состав finders меняется только по данным калибровки выхода по ролям.

## Consequences

- Positive: путь, который сработал случайно (утверждение → сильная модель → код фреймворка), становится правилом. Работающий состав не ломается без измерения.
- Negative: deep дорожает на extractor и проверяющих. Четыре finders, одинаково ошибающиеся на семантике, остаются; опровергнутое больше не удаляется, потому что агенты одной модели ошибаются коррелированно и довод «finders перепроверяют друг друга» не держится.
- **Rejected: замена 12 finders пятью ролями (Security, Bugs, Tests-gap на `strong`, две механические на `standard`) с нарезкой всего diff на шарды по 8 файлов.** Основания не было, число 8 взято из чужого отчёта, где это были файлы, отобранные под вопрос; оценочная цена $60–90 против $25,29.
- Follow-up: пакет C (калибровка) — выход по ролям и effort по роли; пересмотр состава — новым ADR.
