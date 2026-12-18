# ADR-062: Product obligations beyond the core function are a separate /product-baseline skill with a dated knowledge base

- **Affects:** skills/product-baseline/** · skills/mobile-app/SKILL.md · skills/mobile-app/references/contract.md · skills/landing/SKILL.md · skills/landing/references/contract.md
- **Related:** [specs/021-product-baseline-skill](../../specs/021-product-baseline-skill/spec.md) · [ADR-013](adr-013-one-seo-skill-not-a-family.md) · [ADR-017](adr-017-landing-skill-separate-from-seo.md) · [ADR-012](adr-012-skill-scripts-run-on-system-python-3-9.md)

## Context

Продукты автора выходили без того, что есть у любого продукта помимо основной функции: у Subglish не было формы «Сообщить о проблеме», потому что переписывание шло по паритету с legacy. Из 45 чек-листов запуска, прочитанных 2026-12-06, обратную связь из продукта упоминают 5. `/landing` покрывает конверсию страницы, `/mobile-app` — нативные экраны и магазины; правовые сроки этой зоны меняются ежегодно (click-to-cancel, DMCC, Digital Fairness Act).

## Decision

`/product-baseline` — отдельный скилл по форме ADR-017: свой контракт, checklist с условиями применимости и стадиями, файлы фактов с `checked` и `recheck_after`; с соседями связан строкой границы и командой в поле `owner`, код соседей не импортирует.

## Consequences

- Positive: kickoff отбирает пункты по профилю продукта детерминированно (`kickoff_plan.py`), поэтому пропуск вроде формы обращения всплывает до первого коммита, и это проверяет тест.
- Positive: устаревший правовой срок или тариф не выдаётся как действующий — `freshness.py` и примечание в плане.
- Negative: ещё одно описание скилла в контексте каждой сессии, и три скилла держат границу, которую тесты проверяют с трёх сторон.
- Negative: база знаний требует перепроверки — правовые факты каждые 6 месяцев, тарифы каждые 3; без режима `research` она деградирует.
- **Rejected: расширить `/mobile-app` до общего `/app`.** Контракт `/mobile-app` целиком про нативные экраны и магазины; переименование ломает ссылки в его тестах и описании, а общий скилл срабатывал бы на чужие триггеры — та же причина, по которой ADR-017 отверг `/site`.
- **Rejected: правило в `~/.claude/rules/` вместо скилла.** Rules грузятся и оплачиваются на каждом ходу каждой сессии, а механики свежести у правила нет — при ежегодно меняющихся правовых сроках.
- **Rejected: план собирает модель по файлу режима, без скрипта.** Потерянный применимый пункт или затёртый при повторном kickoff статус `done` не ловит ни один тест; скрипт отбора и слияния проверяется на fixture (specs/021 SC-001, SC-002a).
