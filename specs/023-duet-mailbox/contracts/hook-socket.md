# Contract: hook ↔ mailbox socket

Unix socket `~/.claude/duet-mailbox/hook.sock`, права `0600`, каталог `0700`. Один запрос — одно соединение: hook пишет одну строку JSON, почтовый ящик отвечает одной строкой JSON и закрывает соединение. Кодировка UTF-8; невалидные байты hook заменяет (`errors="replace"`).

Common request fields: `op`, `v` (версия протокола, `1`), `pid` (`CLAUDE_PID`), `proc_start`, `session_id`, `cwd`, `at`, `cc_version`, `account`.

Hook отбрасывает событие сам, до сокета, если `CLAUDE_CODE_SESSION_ATTENDED != "1"`, `CLAUDE_CODE_ENTRYPOINT` начинается с `sdk-` или во входе есть `agent_id` (`research.md` R3, FR-019). Нет `CLAUDE_CODE_SESSION_ATTENDED` (старая версия Claude Code) — решает `CLAUDE_CODE_ENTRYPOINT`; нет и его — событие отбрасывается. Нет `CLAUDE_PID` — `pid` берётся у ближайшего предка с именем процесса `claude`. Процессы hook читает только через `/bin/ps` с `LC_ALL=C`: сессия из IDE запускает hooks с урезанным PATH (FR-012), а `lstart` зависит от локали.

`account` — последний компонент `CLAUDE_CONFIG_DIR`, который ставит `cswap run`; переменной нет — `null`. Hook не вызывает `cswap`: один вызов стоит ~0,25 с (`hooks/usage.py`). Метка только для показа, поэтому у сессий, запущенных без `cswap run`, она пустая.

Бюджеты hook: соединение с сокетом — 300 мс для любого `op`; ответ — 300 мс для `observe` и 1,5 с для `deliver` (FR-012: 2 с на весь синхронный `Stop`). Почтовый ящик не задерживает ответ вырезанием секретов: вырезание идёт асинхронным подпроцессом, параллельно для разных соединений.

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

Response: `{"messages": [{"id": 31, "text": "…"}]}` или `{"messages": []}`. Непустой → hook печатает в stdout `{"decision": "block", "reason": "Сообщение автора через Duet:\n…"}` (несколько — одним текстом, FR-024). При `stop_hook_active: true` почтовый ящик сообщения не отдаёт: продолжение уже идёт, очередь заберёт ожидатель (лимит продолжений, `research.md` R4). Почтовый ящик отвечает сразу после claim, а `result_text` вырезает и записывает после ответа. Соединение не установлено за 300 мс или ответ не пришёл за 1,5 с → в spool пишется строка `observe` с `event: Stop` и `text` = `result_text` (spool знает один формат, `data-model.md` §Spool), stdout пустой, exit 0.

## `wait`

Ожидатель с `asyncRewake`. Hook держит соединение открытым.

```json
{"op": "wait"}
```

Responses (одна строка, когда наступает событие):

- `{"messages": [...]}` → hook пишет «Сообщение автора через Duet:\n…» в stderr, exit 2 (будит сессию, `research.md` R1).
- `{"superseded": true}` — запущен новый ожидатель этой сессии → exit 0.
- `{"cancel": true}` — пришёл `UserPromptSubmit` или `SessionEnd` этой сессии → exit 0.

Почтовый ящик отвечает ожидателю только тогда, когда сессия в `idle`. Сообщение работающей сессии остаётся в очереди: его забирает `deliver` в конце хода, а если ход закончился без claim — ожидатель при переходе сессии в `idle`.

Hook выходит с кодом 0 только в четырёх случаях: процесс `CLAUDE_PID` умер (проверка раз в 30 с), пришёл `superseded`, пришёл `cancel`, прошло 86 000 с — до `timeout: 86400`. Сокет недоступен или почтовый ящик закрыл соединение (перезапуск, в том числе во сне Mac) → hook переподключается раз в 10 с, пока процесс жив, и снова шлёт `wait`; новое соединение регистрирует ожидатель заново, поколение разрешает гонку с ожидателем следующего `Stop`.

## Claim semantics

Почтовый ящик помечает сообщения `delivered` одним `UPDATE … WHERE session = ? AND status = 'queued' RETURNING …` до ответа hook. Не больше одного раза (FR-008): если hook упал после claim и до вывода, сообщение потеряно для сессии, а Duet видит его `delivered` без связанного `result`. Связь ответа с сообщением сбрасывает `UserPromptSubmit` сессии (`data-model.md`, `sessions.awaiting_reply`): ход, начатый автором, не отвечает на сообщение Duet.
