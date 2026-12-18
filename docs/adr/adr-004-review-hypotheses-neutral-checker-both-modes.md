# ADR-004: Review hypotheses go to a separate neutral checker, in quick and in deep

- **Related:** [ADR-001](adr-001-deep-review-hypotheses-over-category-finders.md) · [ADR-002](adr-002-review-routing-static-table-no-llm-planner.md) · agreed in package 002 (hypothesis-driven review), retired 2026-09-26

## Context

Сбой на ветке work-backend `030-cookies-parser` случился внутри `/orchestrate-plan`: его R1 всегда запускает quick. Скептик review настроен «default to REFUTED»: для отбора ложных Critical это верно, но гипотезе «нарушение возможно» такая установка даёт CLEAN там, где нужна цитата.

## Decision

Гипотезы извлекаются и проверяются в обоих режимах, quick и deep. Проверяет их отдельная роль checker на `strong`-модели с нейтральной установкой (`skills/review2/references/hypotheses.md` §Checker prompt); скептик потом атакует её BROKEN, как любую Critical/High.

## Consequences

- Positive: на фикстурах 2026-09-26 quick нашёл дефект порядка middleware, который старый quick записал в «подтверждённо исправлены».
- Negative: quick дорожает на checker'ов; по замеру $7,70–8,42 за прогон (`docs/subagent-routing.md` §Measurements).
- **Rejected: гипотезы только в deep.** Сбой был в quick, и deep в цикле `/orchestrate-plan` не запускается.
- **Rejected: проверка гипотез существующим скептиком.** Его презумпция опровержения давит к CLEAN без цитаты.
