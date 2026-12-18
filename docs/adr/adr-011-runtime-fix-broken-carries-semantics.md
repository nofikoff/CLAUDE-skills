# ADR-011: A broken fix with an execution path carries [semantics]

- **Affects:** skills/review2/scripts/review_run.py · skills/review2/references/hypotheses.md
- **Related:** [specs/003-fix-hypothesis-verdicts](../../specs/003-fix-hypothesis-verdicts/spec.md) · [ADR-007](adr-007-broken-fix-keeps-its-residual-grade.md)

> Correction 2026-11-09: пакет 003 снят — agreed in 003, retired `5020393`; ссылка Related ведёт в историю git.

## Context

После ADR-007 подтверждённый BROKEN по исправлению несёт `[fix-broken]` вместо `[fix-unconfirmed]`. R3 `/orchestrate-plan` и `/review-fix` требуют теста по пути исполнения только для `[semantics]` и `[fix-unconfirmed]`, поэтому сломанное исправление чинилось без такого теста — тот сбой, после которого ревью дважды похвалило исправление, пока дефект исполнялся.

## Decision

Строка `[fix-broken]` у fix-гипотезы с путём исполнения получает `[semantics]`; severity остатка не меняется.

## Consequences

- Positive: требование runtime-теста возвращается без нового литерала и без правки `orchestrate-plan`; цель ADR-007 — сходимость — сохраняется, Low/Medium по-прежнему уходят в `leftover_findings` на attempts ≥ 2.
- Negative: `[semantics]` на такой строке означает «нужен тест по пути», а не «утверждение о семантике фреймворка», как у находок finder.
- **Rejected: оставить `[fix-broken]` без метки.** Исправление, которое уже признано сломанным, повторно чинится без теста, проходящего путь.
- **Rejected: новая метка для R3.** Потребовала бы правки промпта R3 и `check-contract.sh`, которую FR-012 запрещает, ради того же поведения, что даёт `[semantics]`.
