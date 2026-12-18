# ADR-003: Haiku is not a tier for any review role, narrow shards included

- **Related:** [specs/002-hypothesis-driven-review](../../specs/002-hypothesis-driven-review/spec.md) · [ADR-002](adr-002-review-routing-static-table-no-llm-planner.md) · [docs/subagent-routing.md](../subagent-routing.md)

> Correction 2026-09-26: пакет 002 снят — agreed in 002, retired `11b617b`; ссылка Related ведёт в историю git.

> Correction 2026-11-06: измерение 2026-09-24 сделано на Haiku 4.5. У `claude-haiku-5-5` окно 1M, поэтому довод про окно 200K из Context к нему не относится; на review он не измерялся. Решение остаётся в силе до нового замера, пересмотр — новым ADR.

## Context

`docs/subagent-routing.md` исключал Haiku, потому что его окно 200K не вмещает ни bundle, ни diff ветки. Для шардов из ≤8 файлов этот довод не работает. Прогон коллеги (work-backend, 2026-09-24): семь нарядов на Haiku дали 0 подтверждённых находок; наряд `J-STRICT` дал 2 ложных, опровергнутых верификатором.

## Decision

Haiku не является уровнем ни одной роли review. Нижний уровень — `standard`.

## Consequences

- Positive: механические правила (`strict_types`, константы, импорты слоёв, сырые запросы) не проверяются моделью с ложными срабатываниями. Это работа PHPStan и arch-тестов проекта.
- Negative: основание — один прогон; при дешёвой узкой работе экономия на Haiku не проверена.
- **Rejected: Haiku для узких шардов из ≤8 файлов.** На прогоне коллеги 2026-09-24 семь нарядов дали 0 подтверждённых находок, `J-STRICT` — 2 ложных.
- Follow-up: калибровка пакета C по роли и модели — повод пересмотреть через новый ADR.
