# ADR-025: A step's state comes from its git markers, computed by a script

- **Affects:** skills/orchestrate-plan/scripts/run_state.py · skills/orchestrate-plan/SKILL.md · agents/implementer.md
- **Related:** [specs/012-orchestrate-plan-resume](../../specs/012-orchestrate-plan-resume/spec.md) · [ADR-012](adr-012-skill-scripts-run-on-system-python-3-9.md)

## Context

`/orchestrate-plan` вёл состояние шагов в Progress Log руками, а с git сверялся только при смерти агента. Усечённый `completed[]`, потерянный envelope и прерывание оставляли commit без записи, `git revert` не мог отменить запись, а совет таблицы для `DRIFT_DETECTED` выполнял шаги повторно. Логика существовала только в прозе, которую исполняет модель, поэтому тестов на неё не было.

## Decision

Шаг выполнен, если в истории прогона есть неотменённый commit с его маркером `[plan: <id>]`, а без такого commit решает запись `**Completed steps:**`; расчёт и следующий ход выдаёт `run_state.py`.

## Consequences

- Positive: незаписанный commit, revert и прерывание обрабатываются как один случай; state machine покрыта тестами на временных git-репозиториях.
- Positive: revert сам открывает шаг, а вердикт spec-verify привязан к commit, поэтому принятое расхождение не блокирует повторно.
- Negative: revert шага без маркера, сделанного через `/plan`, не определяется, и запись автор удаляет сам. Запись отменённого шага остаётся в логе, поэтому `/plan` прочитает его как выполненный.
- Negative: два окна истории (`base_sha` для маркеров, `drift_floor_sha` для drift) вместо одного `last_commit_sha`: иначе принятие drift стирало бы шаги.
- **Rejected: только git, без Progress Log.** `/plan next` и `/plan commit` читают `**Completed steps:**` и маркеров не ставят, поэтому их шаги исчезли бы.
- **Rejected: Progress Log как правда плюс процедура сверки.** Две правды остаются, а revert по-прежнему требует ручного удаления записи из файла, который ведётся только на дописывание.
- **Rejected: правда в git, логика в прозе `SKILL.md`.** State machine остаётся непроверяемой, а аудит 2026-11-02 показал именно это как главную слабость.
