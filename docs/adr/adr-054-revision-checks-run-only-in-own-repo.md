# ADR-054: Check commands of debt entries run only in our own repo, unsandboxed, behind a tree fingerprint

- **Affects:** skills/speckit-revision/scripts/revision.py · skills/docs-for-agents/templates/techdebt-template.md · skills/docs-for-agents/templates/techdebt-README.md
- **Related:** [ADR-055](adr-055-debt-entry-computable-closes-when-and-code-pointer.md)

## Context

`event:` и `measure:` в записи долга несут shell-команду, и ревизия исполняет её через `bash -c`. Ревизия идёт в каждом репо со Spec Kit, в том числе в work-frontend и work-backend, где работает больше двух человек и записи пишут другие. Критерий и принятый риск — ответы автора 2026-11-08 (agreed in 017, retired `6d855aa`).

## Decision

Репо свой, если за 30 дней в него коммитили не больше двух адресов автора без учёта регистра и среди них есть `git config user.email`; только там команда запускается из корня с лимитами 30 с на команду и 300 с на ревизию, а прогон, изменивший дерево или HEAD, читается как «не проверено» и не откатывается.

## Consequences

- Positive: список чужих репо не ведут руками; клон чужого репо без наших commit за 30 дней — чужой.
- Negative / trade-offs: подделка `author.email` и второй автор в маленьком репо не закрыты. Риск равен доверию к коду своего репо: его `make test` и hooks исполнили бы то же самое. Несколько адресов одного человека делают свой репо чужим — ошибка в безопасную сторону.
- **Rejected: только счёт адресов (больше двух — чужой).** Давно не тронутый клон чужого репо прошёл бы как свой, и ревизия выполнила бы команды из чужих записей (review `/plan` 2026-11-08).
- **Rejected: список чужих репо в конфиге.** Его ведут руками, и он устаревает при смене команды.
- **Rejected: запуск команды в temp worktree.** Дерево защищено, но ломаются команды, которые читают `docs/_local/` или untracked данные.
- **Rejected: песочница и allowlist команд.** Риск в своём репо равен доверию к его коду, а песочница от него не защищает: тот же код исполняют тесты и hooks (финальный `/review2` 2026-11-08).
