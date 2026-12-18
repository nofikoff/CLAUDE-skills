# ADR-043: The serp collector is a JS function for browser_run_code_unsafe, and the author approves each load

- **Affects:** skills/seo/scripts/serp_collect.js · skills/seo/scripts/seo_core.py · skills/seo/SKILL.md · skills/seo/references/modes/core.md
- **Related:** [ADR-012](adr-012-skill-scripts-run-on-system-python-3-9.md) · [ADR-016](adr-016-serp-city-by-browser-geolocation-not-uule.md) · [ADR-040](adr-040-serp-browser-volume-limited-by-code.md)

## Context

`contract.md` §Sources определяет `serp-browser` через Playwright MCP, а скрипты скилла работают на stdlib (ADR-012). Проверку места и CAPTCHA должен делать код, а не модель, и параметры запроса не должны становиться кодом (agreed in 008, retired `b20f226`).

## Decision

`seo_core.py collect-code` встраивает параметры в `serp_collect.js` вместо маркера `/*PARAMS*/null` через `json.dumps(..., ensure_ascii=True)`, агент передаёт код в `browser_run_code_unsafe`, а ответ — в `seo_core.py save`; инструмента нет в `allowed-tools`, поэтому каждую загрузку подтверждает автор.

## Consequences

- Positive: `ensure_ascii` экранирует U+2028/U+2029 и любые не-ASCII, поэтому кавычки, `\` и разметка в запросе остаются данными.
- Negative / trade-offs: ответ сборщика проходит через контекст агента дважды (результат инструмента и вход `save`), около 3–5 тыс. токенов на загрузку (example.com, 2026-10-11). Сборщик ничего не пишет, поэтому снять эту цену можно только на стороне MCP.
- Negative / trade-offs: поведение `serp_collect.js` на живой выдаче тестами не покрыто; синтаксис проверяет `node`, если он есть, форму ответа — `save`, разметку — остановка кодом 5.
- **Rejected: агент читает дерево доступности страницы выдачи.** Десятки тысяч токенов на загрузку, и проверку места и CAPTCHA делает модель, а не код.
- **Rejected: отдельный скрипт с пакетом `playwright`.** §Sources определяет `serp-browser` через Playwright MCP, а ADR-012 держит скрипты на стандартной библиотеке.
- **Rejected: `browser_run_code_unsafe` в `allowed-tools` скилла.** Инструмент равносилен выполнению кода; подтверждение каждой загрузки — осознанная цена, и `test_skeleton.py` её закрепляет.
