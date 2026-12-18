# Data Model: Duet mailbox

SQLite в `~/.claude/duet-mailbox/mailbox.db`, режим WAL. Пишет и читает только почтовый ящик; hook базу не открывает.

## Tables

### `sessions` — процесс Claude Code (spec: Session)

| Column | Type | Rule |
|---|---|---|
| `id` | integer pk | |
| `pid` | integer | `CLAUDE_PID` из окружения hook (`research.md` R3) |
| `proc_start` | text | время запуска процесса (`LC_ALL=C /bin/ps -o lstart= -p <pid>`); пара `pid` + `proc_start` уникальна — переиспользованный `pid` даёт новую сессию |
| `name` | text unique | `<basename cwd>-<3 hex>`; hex — от хеша `pid` + `proc_start`; при совпадении — следующие 3 hex; не меняется и не переиспользуется (FR-027) |
| `title` | text null | имя сессии в Claude Code (`session_title` из входа hook) |
| `cwd` | text | |
| `account` | text null | метка аккаунта cswap, только для показа: последний компонент `CLAUDE_CONFIG_DIR` (его ставит `cswap run`), иначе null (`contracts/hook-socket.md`) |
| `state` | text | см. State transitions |
| `state_since` | text | ISO 8601 |
| `last_activity` | text | время последнего события |
| `ended_at`, `end_reason` | text null | |
| `awaiting_reply` | fk → `messages.id` null | последнее сообщение порции Duet, доставленной сессии; следующий `result` получает его в `reply_to` и сбрасывает поле; `UserPromptSubmit` тоже сбрасывает — ход, начатый автором, не ответ на Duet (FR-008) |

### `conversations` — разговор внутри сессии

| Column | Type | Rule |
|---|---|---|
| `session_id` | text pk | `session_id` из входа hook; меняется на `/clear` и `/resume` |
| `session` | fk → `sessions.id` | |
| `started_at`, `source` | text | `source` из `SessionStart`: `startup`, `resume`, `clear`, `compact` |

### `events` — журнал (spec: Event)

| Column | Type | Rule |
|---|---|---|
| `id` | integer pk | монотонный; курсор Duet — по нему |
| `session` | fk → `sessions.id` null | null только у `notice` уровня почтового ящика: замена повреждённой базы, ошибка записи |
| `conversation` | fk → `conversations.session_id` null | |
| `at` | text | время события у hook, не время приёма (spool приходит позже) |
| `kind` | text | `prompt`, `result`, `from_duet`, `notice` |
| `text` | text | после вырезания секретов; при сбое вырезания — `[не записано: ошибка фильтра секретов]` (FR-010) |
| `reply_to` | fk → `messages.id` null | у `result`, который закрывает ход, начатый сообщением Duet (FR-008) |

`events_fts` — FTS5 над `events.text`, `tokenize='unicode61 remove_diacritics 2'`, `content='events'` (FR-023).

### `messages` — сообщения Duet (spec: Outgoing message)

| Column | Type | Rule |
|---|---|---|
| `id` | integer pk | |
| `session` | fk → `sessions.id` | |
| `text` | text | |
| `created_at` | text | |
| `status` | text | `queued` → `delivered` или `undelivered` |
| `claimed_at`, `claimed_by` | text null | `stop` или `waiter`; claim — один `UPDATE … WHERE status = 'queued'` на все сообщения сессии сразу (FR-008, FR-024) |
| `reported_at` | text null | у `undelivered`: когда `read_messages` показал его Duet; показывается один раз (FR-009) |

### `waiters` — ожидатель доставки

| Column | Type | Rule |
|---|---|---|
| `session` | pk, fk → `sessions.id` | один на сессию (FR-024) |
| `generation` | integer | новый ожидатель увеличивает; старый получает `superseded` и выходит с кодом 0 |
| `started_at` | text | |

### `access_log` — внешние вызовы (FR-029)

| Column | Type | Rule |
|---|---|---|
| `id` | integer pk | |
| `at` | text | |
| `tool` | text | имя инструмента |
| `target` | text null | имя сессии у `send`, `session_activity`, фильтр `search` |
| `text_len` | integer null | длина текста у `send`; сам текст не пишется |
| `client_ip` | text null | `CF-Connecting-IP`; пусто у локальных вызовов |
| `outcome` | text | `ok` или код ошибки (`rate_limited`, `session_not_running`, …) |

### `cursor` — одна строка: `last_event_id` (spec: Read cursor)

### `meta` — `schema_version`, `last_purge`

## State transitions (`sessions.state`)

```text
                SessionStart ─► idle
idle ── UserPromptSubmit / доставка сообщения ──► working
working ── Stop / StopFailure / Interrupt ──► idle
working ── Notification(permission_prompt) ──► waiting_permission
working ── Notification(elicitation_dialog / agent_needs_input) ──► waiting_input
waiting_* ── любое следующее событие хода (Stop, UserPromptSubmit) ──► по правилам выше
любое ── SessionEnd, reason ∉ {clear, resume} ──► ended
любое, кроме ended ── процесс pid+proc_start мёртв (проверка раз в минуту) ──► lost
```

`SessionEnd` с `reason` = `clear` или `resume` закрывает разговор, не сессию (FR-025).

## Retention

Раз в час: удалить `events` старше 30 суток (вместе с их строками FTS), `messages` в конечном статусе и `access_log` старше 30 суток, `sessions` в `ended`/`lost` без событий (FR-011, FR-029, SC-007).

## Integrity

- `PRAGMA foreign_keys = ON` на каждом соединении: без него SQLite не проверяет ни одну fk выше.
- `events.text` не длиннее 64 КБ; длиннее — усекается с пометкой (FR-032).
- `meta.schema_version` переносится при запуске почтового ящика; база, которая не открывается или не проходит `PRAGMA quick_check`, переименовывается в `mailbox.db.corrupt-<время>`, создаётся новая, первым событием пишется `notice` (FR-012).

## config.json

`~/.claude/duet-mailbox/config.json`, `0600`; пишет только `duetctl.py`, атомарно (временный файл и `os.replace`). Файл с правами шире `0600` не читается.

| Key | Rule |
|---|---|
| `token` | `secrets.token_urlsafe(32)`, 256 бит (FR-016); почтовый ящик перечитывает его при смене `st_mtime_ns` — прежний перестаёт действовать без перезапуска |
| `host` | публичный хост или null без tunnel; в репозитории только алиас `duet-mailbox.example.com` (FR-018) |
| `port` | 8932 |
| `tunnel_name`, `credentials_file` | named tunnel и его файл credentials в `~/.cloudflared/` |
| `uv`, `gitleaks`, `cloudflared` | абсолютные пути: PATH launchd их не содержит |

## Spool

`~/.claude/duet-mailbox/spool/<pid>-<proc_start>.jsonl`, `0600`: одна строка — одно событие в формате запроса `observe` из `contracts/hook-socket.md`; неудавшийся `deliver` hook пишет тоже строкой `observe` с `event: Stop`, поэтому из spool очередь не забирается никогда. Перед чтением почтовый ящик атомарно переименовывает файл в `<имя>.taking-<время>`: строки, которые hook дописывает в это время, уходят в новый файл. Hook дописывает строку одним `write` с `O_APPEND`. Когда файл дорос до 512 КБ, hook атомарно переименовывает его в `<имя>.1` через `os.replace`, затирая прежний `.1` — так отбрасываются самые старые события без перезаписи файла, в который параллельно пишет другой hook той же сессии; число строк затёртого `.1` прибавляется к `<имя>.lost`. Итого не больше 1 МБ на сессию. Почтовый ящик забирает все файлы при старте и раз в минуту, удаляет принятые (FR-013).
