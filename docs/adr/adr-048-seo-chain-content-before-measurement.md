# ADR-048: The /seo chain puts content before measurement

- **Affects:** skills/seo/scripts/seo_status.py · skills/seo/references/contract.md

## Context

`seo_status.py` называет режимам следующий шаг, и режимы своей очерёдности не держат. Каркас `/seo` вёл цепочку `domain → positions → competitors → core → article`, а база знаний практика (`/seo map`) выбирает страницы по кластерам ядра и пишет их по одной за запуск (agreed in 007, retired `5bc043a`).

## Decision

Цепочка — `domain → core → map → expert → article <page> → positions → competitors`; условия шагов — `contract.md` §Chain.

## Consequences

- Positive: первая страница базы знаний пишется сразу после ядра и карты, измерения идут по уже существующим страницам.
- Negative / trade-offs: позиции и конкуренты не появляются, пока в карте есть хоть одна незаписанная страница базы знаний.
- **Rejected: прежняя очередь, `positions` и `competitors` до `core`.** База знаний ждала бы два измерительных режима, которые для неё ничего не дают.
- **Rejected: `map` без `core`.** Страницы планировались бы по догадке, без данных о спросе.
