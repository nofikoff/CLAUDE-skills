# Contract: hook ↔ mailbox socket

Unix socket `~/.claude/duet-mailbox/hook.sock`, права `0600`, каталог `0700`. Один запрос — одно соединение: hook пишет одну строку JSON, почтовый ящик отвечает одной строкой JSON и закрывает соединение. Кодировка UTF-8; невалидные байты hook заменяет (`errors="replace"`).

Common request fields: `op`, `v` (версия протокола, `1`), `pid` (`CLAUDE_PID`), `proc_start`, `session_id`, `cwd`, `at`, `cc_version`, `account`.

Hook отбрасывает событие сам, до сокета, если `CLAUDE_CODE_SESSION_ATTENDED != "1"`, `CLAUDE_CODE_ENTRYPOINT` начинается с `sdk-` или во входе есть `agent_id` (`research.md` R3, FR-019). Нет `CLAUDE_CODE_SESSION_ATTENDED` (старая версия Claude Code) — решает `CLAUDE_CODE_ENTRYPOINT`; нет и его — событие отбрасывается. Нет `CLAUDE_PID` — `pid` берётся у ближайшего предка с именем процесса `claude`.

Версии: почтовый ящик принимает `v` текущей и предыдущей версии, на другую отвечает `{"error": "unsupported_version"}`, и hook выходит с кодом 0 (FR-032). Текстовые поля длиннее 64 КБ hook усекает сам, до сокета и до spool.

## `observe`

Событие журнала или состояния. Источник — hooks наблюдения (async).

```json
{"op": "observe", "event": "UserPromptSubmit", "title": "…", "text": "…", "detail": {"source": "startup"}}
```

- `event` ∈ `SessionStart`, `UserPromptSubmit`, `Stop`, `StopFailure`, `Interrupt`, `Notification`, `SessionEnd`; неизвестное → почтовый ящик пишет `notice` «формат изменился» с `cc_version` (FR-022).
- `text`: `prompt` у `UserPromptSubmit`, `last_assistant_message` у `Stop`, `message` у `Notification`.
- `detail`: `source` у `SessionStart`, `reason` у `SessionEnd`, `notification_type` у `Notification`.

Response: `{"ok": true}`. Socket unavailable или ответ не пришёл за 300 мс → строка в spool (`data-model.md` §Spool), exit 0.

## `deliver`

Синхронная часть `Stop`: забрать очередь сессии в конце хода. Совмещена с `observe` результата хода, чтобы не запускать второй процесс.

```json
{"op": "deliver", "stop_hook_active": false, "result_text": "…last_assistant_message"}
```

Response: `{"messages": [{"id": 31, "text": "…"}]}` или `{"messages": []}`. Непустой → hook печатает в stdout `{"decision": "block", "reason": "Сообщение автора через Duet:\n…"}` (несколько — одним текстом, FR-024). При `stop_hook_active: true` почтовый ящик сообщения не отдаёт: продолжение уже идёт, очередь заберёт ожидатель (лимит продолжений, `research.md` R4). Socket unavailable за 300 мс → `result_text` в spool, stdout пустой, exit 0.

## `wait`

Ожидатель с `asyncRewake`. Hook держит соединение открытым.

```json
{"op": "wait"}
```

Responses (одна строка, когда наступает событие):

- `{"messages": [...]}` → hook пишет «Сообщение автора через Duet:\n…» в stderr, exit 2 (будит сессию, `research.md` R1).
- `{"superseded": true}` — запущен новый ожидатель этой сессии → exit 0.
- `{"cancel": true}` — пришёл `UserPromptSubmit` или `SessionEnd` этой сессии → exit 0.

Hook сам выходит с кодом 0, если процесс `CLAUDE_PID` умер (проверка раз в 30 с) или socket закрылся; переподключается раз в 10 с, пока процесс жив; выходит через 86 000 с — до `timeout: 86400`.

## Claim semantics

Почтовый ящик помечает сообщения `delivered` одним `UPDATE … WHERE session = ? AND status = 'queued' RETURNING …` до ответа hook. Не больше одного раза (FR-008): если hook упал после claim и до вывода, сообщение потеряно для сессии, а Duet видит его `delivered` без связанного `result`.
