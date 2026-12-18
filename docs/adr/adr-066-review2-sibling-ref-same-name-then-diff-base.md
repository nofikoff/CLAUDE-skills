# ADR-066: Pair the review2 sibling ref by the same branch name first, and fall back to this diff's base before the integration branch

> **Supersedes:** ADR-060 (partial) — the sibling ref is no longer the ticket branch or else `default_base`; the order is the one below · ADR-063 (partial) — a branch name without a key no longer goes straight to the integration branch

- **Affects:** skills/review2/scripts/contract_seam.py · skills/review2/scripts/review_run.py · skills/review2/references/common.md
- **Related:** [ADR-060](adr-060-review2-contract-sibling-pairing.md) · [ADR-063](adr-063-review2-ticket-key-any-prefix-paired-whole.md)

## Context

2026-12-18, `/review2 vs main` в work-frontend: ветка без ключа тикета, у work-backend ветка с тем же именем от `main`. `init` выбрал `staging` соседа (ключа нет → `default_base`), и checker отчитался о полях, которых на `staging` нет, хотя парная ветка их несла. Аргумент `vs main` в выбор ref соседа не попадал вовсе.

## Decision

Ref соседа выбирается по порядку: ветка с тем же именем, что у этого repo → единственная ветка с тем же ключом тикета → ветка соседа с именем базы этого diff (`--base` у `init`, без `origin/`) → `default_base` соседа.

## Consequences

- Positive: ветки одной задачи, названные одинаково в двух repo, связываются без ключа тикета; так автор и называет ветки, когда тикета нет.
- Positive: diff против `main` сверяется с `main` соседа, а не с его `staging`; обе стороны одной правки сливаются в одну ветку.
- Negative: работа прямо на интеграционной ветке (`main` ↔ `main`) теперь подписана в receipt как «одноимённая ветка», а не «ветка интеграции»; выбранный ref тот же.
- Negative: одноимённая ветка соседа, которая относится к другой задаче, станет парой; receipt называет ref и правило, чтобы автор это увидел.
- **Rejected: одноимённая ветка после ключа тикета.** Совпадение имени целиком — более сильный признак пары, чем общий ключ: при двух ветках с ключом выбор уходил в ветку интеграции, хотя одна из них называется так же.
- **Rejected: база только из явного `vs <ref>`, а не любая база `init`.** `init` получает одну `--base`, и найденная по `default_base` база этого repo совпадает с `default_base` соседа в найденных раскладках; отдельный признак «названа автором» — ещё один флаг без другого результата.
- Follow-ups: правила выбора ref — `skills/review2/references/common.md` §Contract sibling, шаг 2.
