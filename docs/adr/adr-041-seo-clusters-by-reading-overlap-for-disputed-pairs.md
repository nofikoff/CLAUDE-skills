# ADR-041: Clusters come from the agent's reading; TOP10 overlap decides only the disputed pairs

- **Affects:** skills/seo/references/modes/core.md · skills/seo/scripts/seo_core.py
- **Related:** [ADR-040](adr-040-serp-browser-volume-limited-by-code.md) · [ADR-042](adr-042-serp-overlap-key-is-the-cited-address.md)

## Context

`/seo core` раскладывает запросы по кластерам и интентам. Каждая загрузка выдачи расходует дневной лимит `serp-browser` (ADR-040), а у проекта сотня запросов и больше. Смысл запроса агент читает без загрузок, но два запроса одной страницы при чтении легко разносятся на две (agreed in 008, retired `b20f226`).

## Decision

Кластеры и интент строит прочтение агента; `seo_core.py overlap` по TOP10 (`OVERLAP_THRESHOLD = 3` общих ключа — один кластер) решает только пару, которую чтение не размещает, и кластер, чей интент не ясен из формулировки.

## Consequences

- Positive: на example.com хватило 10 загрузок из 40 — 6 зёрен и 4 спора.
- Negative / trade-offs: лимит исчерпан до разбора спора — пара остаётся прочтением агента, интент пустым, и режим называет оба.
- **Rejected: кластеры только по выдаче.** Загрузка на каждый запрос: 100 запросов дают 100 загрузок, и риск CAPTCHA перестаёт быть малым.
- **Rejected: кластеры только по смыслу.** Два запроса одной страницы легко разносятся на две.
- **Rejected: интент по выдаче каждого кластера.** 20–40 загрузок на проект сверх зёрен.
