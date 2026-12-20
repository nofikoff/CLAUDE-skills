# duet-mailbox: `apply_event`, `Store.session()` и `TokenReader.error` достижимы только из тестов

- **Next actor:** us
- **Closes when:** event: `apply_event` удалён — `! grep -q 'def apply_event' mcp/duet-mailbox/duet_mailbox/sessions.py`
- **Affects:** mcp/duet-mailbox/duet_mailbox/sessions.py · mcp/duet-mailbox/duet_mailbox/store.py · mcp/duet-mailbox/duet_mailbox/config.py · mcp/duet-mailbox/tests/test_sessions.py
- **Filed:** 2026-12-20
- **Source:** ревью пакета 023 от 2026-12-20, строка 14; `e404bd0`

## Context

Тесты переходов состояний идут через `sessions.apply_event`, а боевой путь — `Observer.record` и `Store.observe`: тест проверяет код, которого в работе нет. `Store.session()` и `TokenReader.error` читают только тесты.

## Action

Перенести тесты переходов на `Observer.record`, удалить `apply_event`; `Store.session()` и `TokenReader.error` — удалить или оправдать боевым вызовом.

## Definition of Done

- [ ] тесты `test_sessions.py` проходят через `Observer.record`
- [ ] `apply_event`, `Store.session()` и `TokenReader.error` удалены, либо у каждого есть вызов вне тестов
