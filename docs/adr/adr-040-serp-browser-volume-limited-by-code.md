# ADR-040: The serp-browser volume is limited by code: a daily load ledger, a pause and a hard stop on CAPTCHA

- **Affects:** skills/seo/scripts/seo_core.py · skills/seo/references/modes/core.md · skills/seo/references/contract.md
- **Related:** [ADR-016](adr-016-serp-city-by-browser-geolocation-not-uule.md) · [ADR-043](adr-043-serp-collector-runs-as-a-browser-run-code-function.md)

## Context

Риск `serp-browser` принят автором в `contract.md` §Sources: `robots.txt` google.com закрывает `/search`, и вероятность блокировки снижают только малый объём и паузы. Для example.com нужно около 16 загрузок зёрен (8 категорий × 2 языка × 1 география) плюс споры; подсказки идут XHR к Google, а не загрузкой страницы (agreed in 008, retired `b20f226`).

## Decision

`seo_core.py collect-code` пишет строку в дневной журнал `docs/_local/seo/loads/YYYY-MM-DD.csv` при каждой выдаче кода, отказывает кодом 3 при `LOADS_PER_DAY` строках за дату, выдерживает `PAUSE_SECONDS` от последней строки, а CAPTCHA останавливает режим без предложения решить её вручную.

## Consequences

- Positive: лимит проверяет тест, а не агент; повторный запуск в тот же день не обнуляет счётчик, переиспользованный сегодняшний снимок загрузкой не считается.
- Загрузка засчитывается в момент выдачи кода, даже если сборщик потом упал: журнал считает обращения к Google, а не снимки.
- Negative / trade-offs: `LOADS_PER_DAY = 40` выведен из размера example.com; проект крупнее собирает ядро за несколько дней.
- **Rejected: счётчик загрузок за запуск в памяти агента.** Его не проверить кодом, и новый запуск в тот же день начинает с нуля.
- **Rejected: счётчик dotfile в `serp/`.** `seo_status.entries` пропускает dotfiles, и счётчик стал бы невидим для статуса.
- **Rejected: предлагать автору решить CAPTCHA вручную.** Решённая CAPTCHA открывает ещё несколько загрузок и приучает к сбору сверх малого объёма, на котором держится принятый риск §Sources.
