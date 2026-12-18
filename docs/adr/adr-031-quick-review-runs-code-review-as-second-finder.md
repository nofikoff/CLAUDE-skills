# ADR-031: Quick review runs the built-in code review as an independent second finder on escalation

- **Affects:** skills/review2/SKILL.md · skills/review2/scripts/review_run.py · skills/review2/scripts/roles.json · skills/review2/references/hypotheses.md
- **Related:** [specs/014-review2-code-review-finder](../../specs/014-review2-code-review-finder/spec.md) · [ADR-001](adr-001-deep-review-hypotheses-over-category-finders.md) · [ADR-002](adr-002-review-routing-static-table-no-llm-planner.md) · [ADR-004](adr-004-review-hypotheses-neutral-checker-both-modes.md)

> Correction 2026-11-05: пакет specs/014-review2-code-review-finder растворён, его каталог удалён из дерева; ссылки на spec и research ведут в историю git (`ledger.sh sha 014`). Замер R1 и стоимость приёмки — `docs/subagent-routing.md` §Measurements, механика цели, данных прогона и защит render — ADR-032.

> Correction 2026-11-06: на проверку идут не все гипотезы `code-review:CR<n>`, а не больше 10 (`CR_HYPOTHESIS_CAP` в `review_run.py`, `hypotheses.md` §Limits). Излишек `render` называет непроверенным на строке «Второй finder». `--max-findings` встроенного skill quick не передаёт: этот выбор липкий и принадлежит автору.

## Context

2026-11-04, work-admin `050-example-feature`: `/review2` quick и встроенный `/code-review high` прошли по одному diff в соседних сессиях и совпали только в 4 темах. Самую ценную находку дал только `/code-review`: гипотезы из spec направили checker'ов quick на то, о чём spec говорит. Нарушение FR-013 и расхождения документации нашёл только `/review2`. Ложная находка `/code-review` дошла до автора без проверки. Замер — [research R1](../../specs/014-review2-code-review-finder/research.md).

## Decision

На триггере эскалации и без явного `prev` quick в одном сообщении с reader'ом вызывает `Skill("code-review", "high <target>")`. Совпавшие находки сливаются в кандидатов reader'а, остальные становятся гипотезами `code-review:CR<n>` и все идут к checker'у.

## Consequences

- Positive: recall на Opus без копии чужого recipe; его ложные находки отсеивает тот же checker, что гипотезы spec; `/orchestrate-plan` получает второй finder в первом раунде без правок.
- Negative / trade-offs: quick на крупном diff дорожает, оценка +60–90% (spec SC-004 держит потолок 100%). Формат результата встроенного скилла не наш: его смена даёт `failed` (`результат не разбирается`), а не отказ отчёта. Пол модели (ADR-002) к роли не применяется.
- **Rejected: последовательная цепочка, где находки `/code-review` идут reader'у подсказкой.** Reader встаёт на чужой список, и пропадает независимость, из-за которой два прохода нашли разное.
- **Rejected: свой агент `reviewer` на Opus с копией recipe `/code-review`.** Копия расходится со встроенным recipe при первом обновлении Claude Code, а «мнение извне нашего набора скиллов» перестаёт быть внешним.
- **Rejected: только документация — автор сам запускает оба review параллельно.** Находки `/code-review` остаются без проверки (ложная №3 в прогоне 050 дошла до автора), единого отчёта нет, `/orchestrate-plan` второго finder'а не получает никогда.
- **Rejected: второй finder в повторных раундах с `prev`.** Повторный раунд гонится за Critical/High; широкий finder приносит туда новые Medium/Low и мешает циклу сойтись.
- Follow-ups: reader на Opus вместо второго finder'а не измерен — новый ADR после замера на той же ветке.
