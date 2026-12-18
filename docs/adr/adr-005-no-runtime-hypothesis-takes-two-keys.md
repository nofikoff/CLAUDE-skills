# ADR-005: A fix with no execution path closes on its own citation, and only with two keys

> **Superseded by:** ADR-057 (partial)

- **Related:** [specs/003-fix-hypothesis-verdicts](../../specs/003-fix-hypothesis-verdicts/spec.md) · [ADR-004](adr-004-review-hypotheses-neutral-checker-both-modes.md)

> Correction 2026-11-09: пакет 003 снят — agreed in 003, retired `5020393`; ссылка Related ведёт в историю git.

## Context

Fix-гипотеза о комментарии, документе или формулировке не может получить runtime-тест по построению, а render требовал цитату теста у каждого CLEAN по исправлению. На прогоне work-admin `042` 2026-10-02 такие гипотезы (H5 финала, H5 и H10 attempt 2) становились High `[fix-unconfirmed]` в каждом раунде, и `/orchestrate-plan` упирался в `REVIEW_NOT_CONVERGING`.

## Decision

Гипотеза закрывается цитатой `file:line` без теста, когда reader (extractor) ставит ей `runtime: false` и называет `artifact`, а checker независимо подтверждает `runtime: false`; security-гипотеза так не закрывается никогда.

## Consequences

- Positive: цикл исправлений перестаёт получать строки, которые кодом закрыть нельзя; INCONCLUSIVE без пути исполнения уходит в «Покрытие», а не в таблицу.
- Negative: render не может механически проверить, что цитата указывает именно на названный артефакт, — ручается второй ключ; принятый CLEAN помечен в «Гипотезы» «без пути исполнения (reader + checker)», подмену видно глазами.
- **Rejected: признак ставит только checker.** Один агент сам объявляет свой CLEAN недоказуемым тестом — ровно та лазейка, которую требование цитаты теста закрывало.
- **Rejected: render выводит признак сам по `recheck` и расширениям `start_files`.** H5 — комментарий в `.php`, проверка по расширению его не пропустит; `recheck` пишет тот же reader, так что это тот же один ключ, только спрятанный.
- Follow-ups: таблица переходов — `skills/review2/references/hypotheses.md` §Verdict transitions.
