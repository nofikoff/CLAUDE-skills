# ADR-020: /landing reads GA4 through analytics-mcp, or through the GA4 interface in the browser when the property is not there

- **Affects:** skills/landing/references/modes/audit.md · skills/landing/references/contract.md
- **Related:** [ADR-017](adr-017-landing-skill-separate-from-seo.md)

## Context

У `analytics-mcp` сейчас одно свойство — `nx-p.com`. Свойство example.com открывается только в браузере под входом автора. Режим `audit` берёт из GA4 доли устройств для сдвига важности и отчёты для пунктов `data` `GA4`. Решено в пакете specs/010 (`/speckit-clarify` 2026-10-12).

## Decision

Источник `ga4` читается через `analytics-mcp`, а если свойства проекта там нет — через интерфейс GA4 в браузере Playwright под входом автора; выгрузка `docs/_local/landing/ga4/` одной формы при обоих способах.

## Consequences

- Positive: аудит страницы со свойством вне `analytics-mcp` получает сдвиг важности по устройствам и основание `измерено ga4`; способ доступа назван в `## Scope` рядом с периодом.
- Positive: колонка `access` (`analytics-mcp` или `browser`) отличает способы, а `device_split.py` разбирает один формат для обоих.
- Negative: путь через интерфейс зависит от входа автора в профиль браузера Playwright и от вёрстки GA4. Нет входа, CAPTCHA или квота — путь недоступен, обхода нет, находки остаются `эвристика`.
- Negative: интерфейс GA4 не снимается: числа читаются из DOM и остаются в выгрузке агрегатами, снимка отчёта для проверки нет. Отчёт, которого выбранный путь не даёт (`Admin > Events` при `analytics-mcp`), пропускает пункты с причиной.
- **Rejected: только analytics-mcp.** Аудит example.com целиком получает основание `эвристика` и ни одного сдвига по устройствам, хотя доступ автора к свойству есть.
- **Rejected: скачивание CSV кнопкой интерфейса.** Формат выгрузки интерфейса меняется без версии и несёт шапку-комментарий, а нужна разбивка одной страницы по устройствам (specs/010 research R4).
