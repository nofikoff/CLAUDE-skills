# ADR-060: Pair the contract sibling by origin, and its ref by the TASK number with a fallback to the integration branch

> **Superseded by:** ADR-063 (partial) · ADR-066 (partial)

- **Affects:** skills/review2/scripts/contract_seam.py · skills/review2/references/common.md
- **Related:** [specs/019-review2-contract-seam](../../specs/019-review2-contract-seam/spec.md) · [ADR-059](adr-059-review2-contract-seam-hypothesis-source.md)

> Correction 2026-12-16: ref соседа выбирается по ключу тикета любого заглавного префикса целиком, а не по номеру одного префикса — [ADR-063](adr-063-review2-ticket-key-any-prefix-paired-whole.md).
## Context

Чтобы проверить шов, `init` должен найти клон соседа и выбрать в нём ref. Автор держит FE и BE соседними каталогами, часто по нескольку worktree на тикет (`_work/work-frontend-TASK-2187`, `work-backend-staging/work-backend-2181-…`), а ветки одного тикета в двух repo несут один номер `TASK-<n>`, но разные хвосты имени.

## Decision

Сосед объявлен строкой `**Contract sibling:**` в корневом `CLAUDE.md` каждой стороны с origin другой; `init` ищет клон с этим origin на глубине 1–2 под родителем своего корня, берёт единственную ветку соседа с тем же `TASK-<n>`, иначе `default_base` соседа, и требует взаимной ссылки на выбранном sha.

## Consequences

- Positive: связка не зависит от того, из какого worktree запущен review, и одинаково работает с ssh- и https-клоном (origin нормализуется до `host/path`).
- Positive: откат на ветку интеграции даёт проверку и без парной ветки — BE-тикет без FE-ветки сверяется с тем, что FE уже выпустил.
- Negative: без `git fetch` ветка, которой нет в refs клона, не проверяется; receipt называет выбранный ref и правило, чтобы автор это видел.
- Negative: клоны глубже двух уровней не находятся; в найденной раскладке автора все пары на глубине 1–2.
- **Rejected: связка только по номеру тикета, без отката.** Ветка одной стороны без пары — частый случай (правка только BE), и шов молчал бы ровно там, где контракт меняется в одну сторону.
- **Rejected: относительный путь к соседу в объявлении.** Из worktree `work-frontend-TASK-2187` путь `../work-backend` ведёт в checkout на `staging`, а не к соседу этого тикета.
- **Rejected: `git fetch` в `init`.** Сеть и креды в подготовке прогона, которая обязана не падать (FR-025), и изменение чужого клона без запроса.
- **Rejected: локальная карта пар в `~/.claude`.** Факт о repo нужен его агентам и без review, а карта на одной машине не видна коллеге; объявление в `CLAUDE.md` repo — один дом.
- **Rejected: копия порядка базовых веток в `contract_seam.py`.** Восьмая копия списка, который `check-contract.sh` уже сверяет вручную; `default_base` из `skills/speckit-retire/scripts/common.sh` вызывается, а не копируется.
- Follow-ups: правила связки — `skills/review2/references/common.md` §Contract sibling.
