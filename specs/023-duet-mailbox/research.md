# Research: Duet mailbox for all Claude Code sessions

Все замеры — 2026-12-18, Claude Code 2.1.352, одноразовые проекты в scratchpad с project-level `.claude/settings.json`, модель Haiku. Каждый замер повторяется теми же шагами: hook-скрипт, проект с ним, `claude` в tmux или `claude -p`.

## R1. Доставка в простаивающую сессию через `asyncRewake`

- **Decision**: Stop-hook с `"asyncRewake": true` и `"timeout": 86400` ждёт сообщение и выходит с кодом 2, текст — в stderr.
- **Rationale**: Замерено. Hook, вышедший с кодом 2 через 20 с и через 660 с после конца хода, разбудил простаивающую сессию; Claude показал «Stop hook feedback» и выполнил просьбу из stderr. Без явного `timeout` действует 600 с — ожидатель погиб бы через 10 минут. Документация hooks: «An `asyncRewake` hook that exits with code 2 wakes an idle session immediately»; «Claude Code still enforces `timeout` on a hook you run with `asyncRewake`».
- **Alternatives considered**: Stop-hook `decision: block` — работает только в конце текущего хода, простаивающую сессию не будит; остаётся вторым путём для работающей сессии. Встроенный канал между сессиями (`messagingSocketPath`) — недокументирован, отклоняет входящие из чужого каталога конфигурации.

## R2. Живые сессии и изменённые hooks

- **Decision**: Регистрация hooks — одна запись в `~/.claude/settings.json`; перезапуск сессий не нужен.
- **Rationale**: Замерено: сессия, запущенная с hook `DELAY=20`, после правки settings проекта на `DELAY=660` запустила hook с новым значением (ожидатель прожил 8 мин 15 с на момент проверки).
- **Older versions**: живые сессии работают на 2.1.336–2.1.352, а бинарники 2.1.336 и 2.1.346 удалены. Замерено на 2.1.348 и 2.1.352 через `claude -p` с project-level settings: записи `Interrupt`, `StopFailure` и `asyncRewake` не ломают файл — соседний `UserPromptSubmit` hook срабатывает; на 2.1.348 файл не ломает и выдуманное событие с незнакомым полем. Поэтому регистрация не выключает hooks в сессиях старых версий, которые не знают новых событий.
- **Alternatives considered**: Перезапуск всех сессий после установки — не нужен.

## R3. Как hook отличает интерактивную сессию от `claude -p`

- **Decision**: Сессия записывается, только если в окружении hook `CLAUDE_CODE_SESSION_ATTENDED=1` **и** `CLAUDE_CODE_ENTRYPOINT` не начинается с `sdk-`. Субагент — если во входе hook есть `agent_id`; его события отбрасываются. Номер процесса Claude — `CLAUDE_PID` из окружения hook.
- **Rationale**: Замерено на трёх видах запуска с hook-дампером на `SessionStart` и `UserPromptSubmit`:

  | Запуск | `ENTRYPOINT` | `SESSION_ATTENDED` | `kind` в файле сессии |
  |---|---|---|---|
  | интерактивная в tmux | `cli` | `1` | `interactive` |
  | `claude -p` из интерактивной сессии | `sdk-cli` | `0` | `interactive` |
  | `claude -p` с `env -i` (как launchd) | `sdk-cli` | `0` | `interactive` |

  Вложенный `-p` перезаписывает унаследованный `cli`. Два признака независимы и совпали во всех запусках. `CLAUDE_PID` присутствует во всех.

  Повторный замер 2026-12-20, Claude Code 2.1.348: `claude -p`, вложенный в интерактивную сессию, и `claude -p` под `env -i` дали в hooks `SessionStart` и `UserPromptSubmit` одно и то же — `CLAUDE_CODE_SESSION_ATTENDED=0` и `CLAUDE_CODE_ENTRYPOINT=sdk-cli`. Бинарники 2.1.336 и 2.1.346 с диска удалены, на них замер не сделан (риск принят: `spec.md` §Clarifications, Review 2026-12-20).
- **Alternatives considered**: Поле `kind` в `sessions/<pid>.json` — у `-p` тоже `interactive`, не различает. Обход дерева процессов до файла сессии — лишний: `CLAUDE_PID` уже в окружении, а файлы сессий профиля cswap лежат в его каталоге конфигурации.

## R4. Лимиты пробуждений и продолжений

- **Decision**: Очередь сессии доставляется одной порцией за пробуждение (FR-024); лимиты на это не влияют.
- **Rationale**: Замерено: 40 пробуждений подряд через `asyncRewake` с интервалом 2 с без ввода человека — Claude Code ни разу не отказал («hook wake limit reached» в бинарнике есть, значение не достигнуто). Лимит подряд продолжений Stop-hook через `decision: block` — 8, сбрасывается вызовом инструмента, поднимается `CLAUDE_CODE_STOP_HOOK_BLOCK_CAP` (документация hooks, строки бинарника). Почтовый ящик использует `decision: block` не больше одного раза за ход.
- **Behavioral finding**: к концу цепочки модель сама отказалась выполнять однообразные просьбы, распознав цикл («Не отвечаю числом. Хук „Duet“ блокирует остановку…»). Одиночное осмысленное сообщение выполняется (R1). Сообщение Duet поэтому приходит с явной рамкой происхождения: «Сообщение автора через Duet: …», а не голым текстом.

## R5. MCP-сервер на Python под `uv run --script`

- **Decision**: `mcp>=2,<3` (как `mcp/gsheets`), `MCPServer` → `streamable_http_app()` внутри Starlette-приложения со своей ASGI-middleware Bearer-токена; `transport_security` с `allowed_hosts` = публичный хост и `127.0.0.1:8932`; `stateless_http=True`, `json_response=True`; uvicorn на `127.0.0.1:8932`; lifespan хоста входит в `mcp.session_manager.run()`.
- **Rationale**: Документация SDK v2.3.0 (context7, `/modelcontextprotocol/python-sdk`): `streamable_http_app()` по умолчанию включает защиту от DNS rebinding и отвечает 421 на чужой `Host`; `allowed_hosts` — точные строки; при монтировании в Starlette встроенный lifespan отключается и его нужно войти вручную. Stateless + JSON-ответ: Duet делает короткие вызовы инструментов, обратный канал (elicitation, sampling) не нужен.
- **Alternatives considered**: TypeScript на Bun — Bun только в каталоге nvm, hook из IDE его не найдёт. FastMCP-сторонний пакет — лишняя зависимость при официальном SDK.

## R6. Где выполняется вырезание секретов

- **Decision**: Почтовый ящик вырезает секреты при приёме события, до записи в журнал: `gitleaks stdin` (правила по умолчанию плюс `~/.claude/.gitleaks.toml`) и точные значения секретов из локальных файлов (загрузчик `load_secrets` из `githooks/leakscan.py`). Любой сбой — текст не записывается, вместо него пометка. Hook передаёт сырой текст только по unix-сокету `0600`; spool — файлы `0600` в каталоге `0700`.
- **Rationale**: Hook ограничен Python 3.9 и стандартной библиотекой (ADR-012: IDE запускает hooks с `/usr/bin/python3` 3.9.6, замерено), правила gitleaks в нём не воспроизвести. Замерено: `gitleaks stdin --report-format json` нашёл случайный `ghp_…` за 15 мс и вернул значение со столбцами начала и конца. Текст не покидает Mac невырезанным; сырой текст в spool лежит на том же диске, что и transcripts Claude Code (`cleanupPeriodDays: 3650`), так что новой точки утечки нет. Шаблоны с низкой энтропией (`A1b2…`) gitleaks пропускает — это его поведение и для коммитов.
- **Alternatives considered**: Четыре regex в hook (первая версия spec) — skeptic показал, что локальные секреты автора не покрыты. Перенос правил gitleaks в stdlib-код hook — копия, которая разойдётся с оригиналом.

## R7. Состояние вне публичного репозитория

- **Decision**: Каталог состояния — `~/.claude/duet-mailbox/` (`0700`): `mailbox.db`, `spool/`, `hook.sock`, `config.json` (`0600`: хост, токен), `logs/`. Код — `~/.claude/mcp/duet-mailbox/`.
- **Rationale**: `.gitignore` в `~/.claude` — белый список (`/*`, затем `!/mcp/` и другие); `/duet-mailbox/` в нём нет, значит каталог игнорируется. Внутри `/mcp/` игнорируется только `node_modules/` и PNG Playwright — состояние туда класть нельзя. Образец — `~/.claude/playwright/` (профиль вне белого списка). Длина пути сокета — 45 байт при пределе 104.
- **Alternatives considered**: `~/Library/Application Support/` — работает, но разносит состояние инструмента и его код по разным деревьям без выигрыша.

## R8. Происхождение вызовов Duet и авторизация connector

- **Decision**: Публичный HTTPS на 443 через named tunnel; авторизация — API key `Authorization: Bearer`; WAF пропускает `160.79.104.0/21` и `153.61.208.0/20`.
- **Rationale**: support.claude.com, статья 11175166 (прочитана 2026-12-18): «Claude connects to your remote MCP server from Anthropic's cloud infrastructure… true across every Claude client»; методы входа — OAuth, API key (`Authorization: Bearer`, без префикса или свой заголовок), без входа. platform.claude.com/docs/en/api/ip-addresses: исходящие диапазоны выше; «don't use them as your only access control». Duet в статье не назван — проверяется приёмкой (`quickstart.md`, сценарий 5).
- **Alternatives considered**: OAuth-сервер — вторая поверхность (discovery, token endpoint) без выигрыша для одного пользователя.
