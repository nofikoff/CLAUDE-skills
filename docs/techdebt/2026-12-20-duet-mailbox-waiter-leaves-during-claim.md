# duet-mailbox: ожидатель, ушедший во время claim, оставляет порцию доставленной, а сессию working

- **Next actor:** us
- **Closes when:** event: в `Store` есть `unclaim` — `grep -q 'def unclaim' mcp/duet-mailbox/duet_mailbox/store.py`
- **Affects:** mcp/duet-mailbox/duet_mailbox/store.py · mcp/duet-mailbox/duet_mailbox/intake.py · mcp/duet-mailbox/duet_mailbox/sessions.py
- **Filed:** 2026-12-20
- **Source:** ревью пакета 023 от 2026-12-20, строка 13; `e404bd0`

## Context

`Delivery._offer` делает claim: сообщения становятся `delivered`, сессия — `working`. Если соединение ожидателя к этому моменту закрылось (`waiter.future` завершён), `waiter.answer` ничего не отправляет: порция потеряна для сессии, а Duet видит `delivered` без ответа, и сессия остаётся `working` без хода.

## Action

После claim перепроверить `waiter.future`; если ожидатель ушёл, вернуть порцию в `queued` и состояние сессии — `Store.unclaim`, одной транзакцией.

## Definition of Done

- [ ] тест: ожидатель уходит между проверкой и claim; сообщения снова `queued`, сессия `idle`, следующий ожидатель получает порцию
- [ ] `contracts/hook-socket.md` §Claim semantics: исключение «не больше одного раза» для ушедшего ожидателя
