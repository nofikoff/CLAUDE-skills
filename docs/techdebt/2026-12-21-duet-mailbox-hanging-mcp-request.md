# duet-mailbox: после хода Duet один MCP-запрос остаётся открытым

- **Next actor:** us
- **Closes when:** event: остановка с открытым запросом Duet не пишет traceback `CancelledError`, и это держит тест — `grep -q 'def test_a_request_left_open_stops_without_a_traceback' mcp/duet-mailbox/tests/test_server.py`
- **Affects:** mcp/duet-mailbox/server.py · mcp/duet-mailbox/duet_mailbox/http.py
- **Filed:** 2026-12-21
- **Source:** приёмка пакета 023, 2026-12-20 (`specs/023-duet-mailbox/tasks.md` Progress Log, main.step-5.2-6.2)

## Context

После каждого хода Duet через cloudflared один авторизованный запрос к `/duet` остаётся незавершённым в MCP SDK. До `97f0449` из-за него `kickstart -k` оставлял старый процесс сиротой. Теперь срок `timeout_graceful_shutdown` (`server.py`) его отменяет, и в лог пишется traceback `CancelledError`. Какой запрос Duet висит — GET-поток уведомлений streamable HTTP или незакрытый POST — не установлено.

## Action

По `access_log` и логу uvicorn определить метод и заголовки висящего запроса. Если это GET-поток при stateless-режиме, отвечать на него `405` по спецификации streamable HTTP; иначе закрывать его штатно при остановке, без traceback.

## Definition of Done

- [ ] тест `test_a_request_left_open_stops_without_a_traceback`: открытый запрос того же вида не мешает остановке и не даёт traceback
- [ ] вживую: после вызова инструмента из Duet и `launchctl kickstart -k gui/$(id -u)/local.claude.duet-mailbox` число строк `CancelledError` в `~/.claude/duet-mailbox/logs/mailbox.log` не растёт
- [ ] `contracts/duet-tools.md` или README называет, как вход отвечает на этот запрос
