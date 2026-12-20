# Data Model: Duet mailbox

SQLite в `~/.claude/duet-mailbox/mailbox.db`, режим WAL. Пишет и читает только почтовый ящик; hook базу не открывает.

## Tables

### `sessions` — процесс Claude Code (spec: Session)

| Column | Type | Rule |
|---|---|---|
| `id` | integer pk | |
| `pid` | integer | `CLAUDE_PID` из окружения hook (`research.md` R3) |
| `proc_start` | text | время запуска процесса, как печатает `/bin/ps -o lstart= -p <pid>` под `TZ=UTC` и `LC_ALL=C` (`lstart` — местное время без смещения: смена часового пояса не должна давать живому процессу другое время запуска, а локаль — другой язык); пара `pid` + `proc_start` уникальна — переиспользованный `pid` даёт новую сессию |
| `name` | text unique | `<basename cwd>-<3 hex>`; hex — от хеша `pid` + `proc_start`; при совпадении — следующие 3 hex; не меняется и не переиспользуется (FR-027) |
| `title` | text null | имя сессии в Claude Code, после вырезания секретов. Два источника в hook: `session_title` из входа (только у сессии, которую автор назвал сам) и, если его нет, `name` из `<каталог конфигурации>/sessions/<pid>.json`. Файл читается без ожидания (`O_NONBLOCK`), только обычный файл, не больше 64 КБ; любой сбой чтения — `null`. Более новое событие заменяет заголовок; событие старше `state_since` (см. State transitions) может только заполнить пустой |
| `cwd` | text | |
| `state` | text | см. State transitions |
| `state_since` | text | ISO 8601 |
| `last_activity` | text | время последнего события |
| `ended_at`, `end_reason` | text null | |
| `awaiting_reply` | fk → `messages.id` null | последнее сообщение порции Duet, доставленной сессии; следующий `result` получает его в `reply_to` и сбрасывает поле; `UserPromptSubmit` тоже сбрасывает — ход, начатый автором, не ответ на Duet (FR-008). Не сбрасывает запрос, которым Claude Code начинает ход сам: пробуждение ожидателя, конец фоновой задачи (`contracts/hook-socket.md` §observe) |

### `conversations` — разговор внутри сессии

| Column | Type | Rule |
|---|---|---|
| `session_id` | text pk | `session_id` из входа hook; меняется на `/clear` и `/resume` |
| `session` | fk → `sessions.id` | |
| `started_at`, `source` | text | `source` из `SessionStart`: `startup`, `resume`, `clear`, `compact` |
| `ended_at` | text null | `SessionEnd` разговора; более новый `SessionStart` того же `session_id` (`/resume`) сбрасывает его в null. Ожидатель, начатый до `ended_at`, отменяется (`contracts/hook-socket.md` §wait) |

`SessionStart` с `source = resume` в сессии, которая не открывала этот разговор (он записан за другой сессией), оставляет в журнале новой сессии `notice` «возобновлён разговор сессии `<имя прежней>`» с `uid` `resume:<session.id>:<session_id>`: строка разговора остаётся у прежней сессии, и это единственная связь. Повторный старт и копия из spool второго `notice` не добавляют. `/resume` в том же процессе и разговор, которого нет в базе, `notice` не оставляют (spec §Edge Cases).

### `events` — журнал (spec: Event)

| Column | Type | Rule |
|---|---|---|
| `id` | integer pk | монотонный; курсор Duet — по нему |
| `uid` | text null, unique | `uid` события от hook: копия, пришедшая и по сокету, и из spool, записывается один раз (`INSERT … ON CONFLICT (uid) DO NOTHING`, не `INSERT OR IGNORE`: тот проглотил бы и нарушение `CHECK`). Строки без `uid` — `from_duet` и служебные `notice`. События без строки журнала (`SessionStart`, `SessionEnd`, `Interrupt`, запрос, которым Claude Code начинает ход сам) не дедуплицируются: вторая копия не новее состояния, которое поставила первая, а такой запрос правило `contracts/hook-socket.md` §observe узнаёт и во второй копии |
| `session` | fk → `sessions.id` null | null только у `notice` уровня почтового ящика: замена повреждённой базы, ошибка записи |
| `conversation` | fk → `conversations.session_id` null | |
| `at` | text | время события у hook, не время приёма (spool приходит позже) |
| `kind` | text | `prompt`, `result`, `from_duet`, `notice`. `prompt` — только запрос автора: ход, который Claude Code начал сам, строки `prompt` не оставляет, и его `result` стоит без неё |
| `text` | text | после вырезания секретов; при сбое вырезания — `[не записано: ошибка фильтра секретов]` (FR-010) |
| `reply_to` | fk → `messages.id` null | у `result`, который закрывает ход, начатый сообщением Duet (FR-008) |

`events_fts` — FTS5 над `events.text`, `tokenize='unicode61 remove_diacritics 2'`, `content='events'` (FR-023).

### `messages` — сообщения Duet (spec: Outgoing message)

| Column | Type | Rule |
|---|---|---|
| `id` | integer pk | |
| `session` | fk → `sessions.id` | |
| `text` | text | как отправил Duet, только пока сообщение `queued`; после claim и до замены — тоже как отправлено (в сессию оно уходит как есть, FR-010). Затем — после вырезания секретов: вместе со строкой `from_duet` у доставленного, проходом `Delivery.scrub` у остальных (очередь завершённой или потерянной сессии, порция без записи журнала, строки базы до `redacted_at`). `read_messages` не показывает `undelivered`, пока текст не заменён |
| `created_at` | text | |
| `status` | text | `queued` → `delivered` или `undelivered`; claim ожидателя, клиент которого ушёл до ответа, возвращает порцию из `delivered` в `queued` (`contracts/hook-socket.md` §Claim semantics) |
| `claimed_at`, `claimed_by` | text null | `stop` или `waiter`; claim — один `UPDATE … WHERE status = 'queued'` на все сообщения сессии сразу (FR-008, FR-024) |
| `reported_at` | text null | у `undelivered`: когда `read_messages` показал его Duet; показывается один раз (FR-009) |
| `redacted_at` | text null | когда текст заменён отфильтрованным; null у строки не в `queued` — текст ещё как отправлен |

Ожидатель доставки в базе не хранится: ожидатели живут в памяти почтового ящика, по одному на сессию (FR-024), а какой остаётся, решает `at` (`contracts/hook-socket.md` §wait). Таблица `waiters` с `generation` была в схеме v1 и удалена в v3.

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

**Событие старше `sessions.state_since` не меняет ни состояние, ни `awaiting_reply`, ни ожидателя**: hooks идут параллельно, а spool приходит позже, и запрос, более старый, чем уже применённый `Stop`, не должен снова открывать ход. Такое событие записывается в журнал и может только заполнить пустой `title`; `last_activity` только растёт. Claim самого почтового ящика — не позднее событие hook, и это правило к нему не применяется.

## Retention

Раз в час: удалить `events` старше 30 суток (вместе с их строками FTS), `messages` в конечном статусе и `access_log` старше 30 суток, `sessions` в `ended`/`lost` без событий (FR-011, FR-029, SC-007).

## Integrity

- `PRAGMA foreign_keys = ON` на каждом соединении: без него SQLite не проверяет ни одну fk выше.
- `events.text` не длиннее 64 КБ; длиннее — усекается с пометкой (FR-032).
- `PRAGMA secure_delete = ON` на каждом соединении: текст, который таблица очереди теряет (замена, retention), затирается в странице, а не остаётся в свободном месте. После замены текста как отправлено выполняется `PRAGMA wal_checkpoint(TRUNCATE)`: WAL хранит прежние страницы до checkpoint. Checkpoint, который не удался, пишется в лог и не прерывает работу — замена уже зафиксирована.
- `meta.schema_version` переносится при запуске почтового ящика, каждая версия — в своей транзакции: v1 — исходная схема; v2 — `messages.redacted_at` и частичный индекс по строкам без замены; v3 — `DROP TABLE waiters`; v4 — `ALTER TABLE sessions DROP COLUMN account` (метки аккаунта cswap нет, `spec.md` §Clarifications, Decision 2026-12-20). Строки базы v1 приходят без `redacted_at`, и первый проход `Delivery.scrub` их заменяет. База, которая новее почтового ящика, не открывается. База, которая не открывается или не проходит `PRAGMA quick_check`, переименовывается в `mailbox.db.corrupt-<время>`, создаётся новая, первым событием пишется `notice` (FR-012).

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

`~/.claude/duet-mailbox/spool/<pid>-<proc_start>.jsonl`, `0600`: одна строка — одно событие в формате запроса `observe` из `contracts/hook-socket.md`; неудавшийся `deliver` hook пишет тоже строкой `observe` с `event: Stop`. Строку в spool hook пишет и при ответе `write_failed` или `internal` (почтовый ящик мог не записать событие; повтор с тем же `uid` ничего не стоит, потерянное событие не вернуть). Поэтому из spool очередь не забирается никогда. Перед чтением почтовый ящик атомарно переименовывает файл в `<имя>.taking-<время>`: строки, которые hook дописывает в это время, уходят в новый файл. Hook дописывает строку одним `write` с `O_APPEND`. Когда файл дорос до 512 КБ, hook атомарно переименовывает его в `<имя>.1` через `os.replace`, затирая прежний `.1` — так отбрасываются самые старые события без перезаписи файла, в который параллельно пишет другой hook той же сессии; число строк затёртого `.1` прибавляется к `<имя>.lost`. Итого не больше 1 МБ на сессию. Почтовый ящик забирает все файлы при старте и раз в минуту, удаляет принятые (FR-013).
