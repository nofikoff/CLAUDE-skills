# Implementation Plan: Duet mailbox for all Claude Code sessions

**Branch**: `023-duet-mailbox` (пакет и код пишутся в `main`, constitution I) | **Date**: 2026-12-18 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/023-duet-mailbox/spec.md`

## Summary

Hook из общего `~/.claude/settings.json` срабатывает в каждой интерактивной сессии под любым аккаунтом cswap и передаёт локальному почтовому ящику запросы автора и ответы Claude. Почтовый ящик под launchd ведёт журнал в SQLite, вырезает секреты до записи и отдаёт Duet MCP-инструменты через named tunnel Cloudflare. Сообщение Duet сессия забирает сама: работающая — в конце хода через `decision: block`, простаивающая — через ожидатель с `asyncRewake` (`research.md` R1, R4).

## Technical Context

**Language/Version**: почтовый ящик — Python ≥ 3.11 под `uv run --script` (замерено: `uv` поднимает 3.13.13); hook — Python 3.9, только стандартная библиотека (ADR-012: IDE запускает hooks с `/usr/bin/python3` 3.9.6)

**Primary Dependencies**: `mcp>=2,<3` (Starlette, uvicorn приходят с ним), `gitleaks` 8.30 (`/opt/homebrew/bin`), `cloudflared` 2026.10.3, launchd

**Storage**: SQLite, режим WAL, FTS5 с `unicode61` для поиска (замерено: находит кириллицу без учёта регистра в 3.13 и 3.9); каталог состояния `~/.claude/duet-mailbox/` вне белого списка `.gitignore` (`research.md` R7)

**Testing**: `unittest` из стандартной библиотеки, как `githooks/tests/`; тесты hook запускаются под `/usr/bin/python3` 3.9; интеграционный тест — MCP-клиент SDK против `/duet` на localhost

**Target Platform**: macOS этого Mac, launchd agents пользователя

**Project Type**: локальный демон + hook-клиент + CLI управления

**Performance Goals**: hook наблюдения ждёт сокет не дольше 300 мс и всегда выходит с кодом 0; синхронная часть Stop — не дольше 2 с в худшем случае; событие видно Duet за 5 с (SC-001)

**Constraints**: публичный репозиторий — реальный хост, токен и chat id только в каталоге состояния; нет входящего порта; ожидатель — `timeout: 86400`; `decision: block` не чаще раза за ход (лимит 8 подряд, R4)

**Scale/Scope**: ~12 одновременных сессий; ~4,3 тыс. запросов автора за 30 дней (замер skeptic по transcripts) плюс столько же ответов — журнал порядка 10 тыс. событий

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Status |
|---|---|
| I. Live configuration | complies: всё в `main`; hooks регистрируются одной правкой `settings.json`, живые сессии подхватывают её без перезапуска (R2) |
| II. Single source for skills and agents | not applicable: ни skills, ни agents не добавляются |
| III. One rationale, one canonical home | complies: README почтового ящика ссылается на spec и research, обоснования не копирует |
| IV. Latin script for tech terms | complies: описания инструментов и пометки — по `rules/response-style.md` §Terminology |
| V. Density | complies |
| VI. Writes go through Edit/Write | complies: правку `settings.json` делает основная сессия через Edit (`hooks/scope_check.sh` запрещает её субагентам); launchd plist и конфиг tunnel пишет программа `duetctl.py` вне репозитория — это запись программы, не агента |
| VII. Plan scope is the authored root | complies: шаги с кодом в `tasks.md` называют корень `mcp/**`; шаг документов — `mcp/duet-mailbox/README.md`, `CLAUDE.md`, `.claude/CLAUDE.md`; `settings.json` пишет основная сессия вне прогона (`skip: true`) |

ADRs, по `adr_affects.py match` для путей плана:

| ADR | Status |
|---|---|
| ADR-033 (`allowed_paths` шага с кодом — корень исходников) | complies: `/plan-fix` назовёт корни, не подкаталоги |
| ADR-036 (числа usage — из snapshot строки состояния и пула cswap) | complies: `hooks/usage*` не затрагиваются; аккаунт cswap журнал не хранит (Decision 2026-12-20 в `spec.md` §Clarifications) |
| ADR-037 (исчерпанное окно квоты держится до сброса) | complies: не затрагивается |
| ADR-038 (порог close-step доводит правку и предлагает `/commit`) | complies: не затрагивается |
| ADR-064 (публичный репозиторий из одного корневого commit) | complies: история не переписывается; идентифицирующее не попадает в отслеживаемые файлы (FR-018) |
| ADR-065 (приватная часть — отдельный репозиторий за символьными ссылками) | complies: `mcp/duet-mailbox/` публичный, без ссылки в `private/`; реальный хост — в `config.json` вне репозитория и в списке алиасов `private/` |
| ADR-012 (скрипты на системном Python 3.9) — без `Affects`, применяется к hooks по соглашению (`hooks/usage.py`, `githooks/leakscan.py`) | complies: `hook.py` — 3.9, stdlib, тесты под `/usr/bin/python3`; сервер под `uv` — не hook и не skill-скрипт |

ADRs without Affects: 7.

## Project Structure

### Documentation (this feature)

```text
specs/023-duet-mailbox/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── duet-tools.md        # MCP-инструменты для Duet
│   ├── hook-socket.md       # протокол hook ↔ почтовый ящик
│   └── settings-hooks.md    # регистрация в ~/.claude/settings.json
└── tasks.md                 # /speckit-tasks
```

### Source Code (repository root)

```text
mcp/duet-mailbox/
├── README.md                # расположение, эксплуатация, как у mcp/playwright/README.md
├── server.py                # uv script: конфиг, uvicorn, lifespan, сокет, периодические задачи
├── hook.py                  # Python 3.9, stdlib: наблюдение, доставка в конце хода, ожидатель
├── duetctl.py               # install / uninstall / rotate-token / status / tunnel-off
├── duet_mailbox/
│   ├── __init__.py
│   ├── config.py            # каталог состояния, config.json, права 0700/0600
│   ├── store.py             # схема SQLite, журнал, очередь, курсор, FTS5, очистка 30 дней
│   ├── sessions.py          # состояния, имена, живость по CLAUDE_PID и времени запуска
│   ├── intake.py            # unix-сокет: приём событий, claim, ожидание
│   ├── redact.py            # gitleaks stdin + точные значения (githooks/leakscan.py)
│   ├── spool.py             # приём отложенных событий при старте и раз в минуту
│   ├── tools.py             # MCP-инструменты Duet
│   └── http.py              # Starlette: Bearer-middleware, allowed_hosts, монтирование MCP
└── tests/
    ├── test_config.py
    ├── test_duetctl.py
    ├── test_store.py
    ├── test_sessions.py
    ├── test_intake.py
    ├── test_redact.py
    ├── test_spool.py
    ├── test_http.py
    ├── test_tools.py
    └── test_hook.py          # под /usr/bin/python3 3.9

settings.json                # девять записей hooks на семи событиях (contracts/settings-hooks.md)
CLAUDE.md                    # раздел о почтовом ящике рядом с §Playwright MCP
.claude/CLAUDE.md            # строка карты: изменение mcp/duet-mailbox → README и contracts/
```

Вне репозитория (пишет `duetctl.py install`): `~/Library/LaunchAgents/local.claude.duet-mailbox.plist`, `~/Library/LaunchAgents/local.claude.duet-tunnel.plist`, `~/.claude/duet-mailbox/` (состояние, конфиг tunnel, логи). Вне репозитория: named tunnel, запись DNS и правило WAF в Cloudflare — основная сессия через Playwright в аккаунте автора; connector в Duet — автор; хост в списке алиасов приватного репозитория — уже есть (проверено 2026-12-18).

**Structure Decision**: один каталог `mcp/duet-mailbox/` по образцу `mcp/playwright/` и `mcp/gsheets/`: сервер, hook и CLI держатся вместе, потому что делят протокол сокета и схему. Hook лежит здесь, а не в `hooks/`: `hooks/scope_check.sh` запрещает субагентам писать в `hooks/**`, а hook меняется вместе с протоколом. Каталог публичный: в коде нет хоста и токена (`config.json` в каталоге состояния).

## Complexity Tracking

Нарушений Constitution Check нет.
