# duet-mailbox: после Esc или ошибки API сообщение Duet ждёт следующего хода автора

- **Next actor:** us
- **Closes when:** event: `UserPromptSubmit` больше не снимает ожидателя до хода — `! grep -q '_CANCELLING = ("UserPromptSubmit"' mcp/duet-mailbox/duet_mailbox/intake.py`
- **Affects:** mcp/duet-mailbox/duet_mailbox/intake.py · mcp/duet-mailbox/hook.py
- **Filed:** 2026-12-20
- **Source:** ревью пакета 023 от 2026-12-20, строка 4; `e404bd0`

## Context

`UserPromptSubmit` отменяет ожидателя (`_CANCELLING`), а новый стартует на `Stop`. Ход, прерванный Esc (`Interrupt`) или ошибкой API (`StopFailure`), `Stop` не даёт: сессия становится `idle` без ожидателя, и сообщение Duet уходит в конце следующего хода автора. `send` честно отвечает `delivery: next_turn` (`contracts/duet-tools.md`), но сообщение всё равно не будит сессию.

## Action

Вариант 1 (правильный): ожидатель, начатый до хода, не отменять на `UserPromptSubmit`, а держать «спящим» — он будит сессию, только когда она в `idle`. Вариант 2: замером выяснить, срабатывает ли `asyncRewake` на `StopFailure`, и повесить на него второй `H wait`. Выбор — после замера.

## Definition of Done

- [ ] тест: `UserPromptSubmit`, затем `Interrupt` без `Stop`; `send` отвечает `waiter`, сессия просыпается
- [ ] `contracts/hook-socket.md` §wait описывает новое правило отмены
