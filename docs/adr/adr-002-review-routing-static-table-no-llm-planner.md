# ADR-002: Review routing is a role table with a floor check, not an LLM planner

- **Related:** [specs/002-hypothesis-driven-review](../../specs/002-hypothesis-driven-review/spec.md) · [ADR-001](adr-001-deep-review-hypotheses-over-category-finders.md) · [docs/subagent-routing.md](../subagent-routing.md)

> Correction 2026-09-26: пакет 002 снят — agreed in 002, retired `11b617b`; ссылка Related ведёт в историю git. Таблица ролей — `skills/review2/scripts/roles.json`.

## Context

У коллеги планировщик на opus на каждый прогон назначает 28 нарядам модель, effort и файлы, а отдельная проверка следит за нижними границами. У нас состав ролей фиксирован (12 finders deep, extractor, проверяющий, скептик — ADR-001). Решение модели о маршрутизации не воспроизводится, и два прогона одной ветки становятся несравнимыми.

## Decision

Минимальный уровень модели и профиль роли — данные в `skills/review2/scripts/roles.json`, на которые ссылается `docs/subagent-routing.md`. Группы файлов режет скрипт; он же проверяет, что ни один запуск не ниже пола и что каждая роль запущена или пропущена с записанной причиной.

## Consequences

- Positive: маршрутизация одинакова на каждом прогоне; пропуск роли всегда виден в покрытии отчёта с причиной.
- Negative: решение о пропуске роли остаётся за dispatching session, а не за независимым планировщиком. Проверка ловит пропуск без причины, но не плохую причину.
- **Rejected: планировщик на LLM, назначающий модель, effort и файлы на каждый прогон.** Его решение не воспроизводится, и два прогона одной ветки становятся несравнимыми.
- Follow-up: если число ролей вырастет до десятков, планировщик снова становится вариантом — через новый ADR.
