# duet-mailbox: имя сессии читается из недокументированного `sessions/<pid>.json`, а не из `claude agents --json`

- **Next actor:** none
- **Closes when:** event: hook берёт имя сессии из `claude agents --json` — `grep -q 'agents.*--json' mcp/duet-mailbox/hook.py`
- **Affects:** mcp/duet-mailbox/hook.py · mcp/duet-mailbox/duet_mailbox/protocol.py · mcp/duet-mailbox/duet_mailbox/sessions.py
- **Filed:** 2026-12-20
- **Source:** сообщение автора 2026-12-20; замер 2026-12-20 на Claude Code 2.1.353; документация — [agent-view, List sessions as JSON](https://code.claude.com/docs/en/agent-view.md)

## Context

Hook берёт имя сессии из поля `name` файла `<каталог конфигурации>/sessions/<pid>.json`. Почтовый ящик определяет живость сессии по `/bin/ps -o lstart=`. По документации `claude agents --json` — поддерживаемый способ читать состояние сессий снаружи Claude Code, но замер 2026-12-20 показал, что ни один из двух источников он не заменяет:

- **Формат.** Массив записей. У интерактивной сессии есть `pid`, `cwd`, `kind`, `startedAt` (epoch ms), `sessionId`, `name`, `status` (`busy` / `waiting` / `idle`), а при `waiting` ещё `waitingFor`. Это совпадает с таблицей документации.
- **Охват.** Команда читает `<CLAUDE_CONFIG_DIR>/sessions/*.json` того каталога, под которым её запустили. В каталоге по умолчанию она нашла 14 интерактивных сессий, то есть все живые процессы `claude`. В обоих каталогах профилей cswap — 0. Во временном каталоге с одной скопированной `sessions/<pid>.json` — ровно эту сессию. Почтовый ящик под launchd запускает команду без `CLAUDE_CONFIG_DIR`, поэтому сессий из других каталогов не увидит, а каталог конкретной сессии он не знает: метки аккаунта нет с 2026-12-20.
- **`startedAt` — не время запуска процесса.** На 14 сессиях оно позже `lstart` на 0,5–3,2 с. Ключ сессии `(pid, proc_start)` нельзя перевести на `startedAt`, не переименовав все живые сессии (FR-027).
- **Время.** 0,07–0,08 с на вызов (три прогона). Столько же под `env -i HOME=… PATH=/usr/bin:/bin:/usr/sbin:/sbin` без TTY по абсолютному пути `~/.local/bin/claude` (символьная ссылка на текущую версию); вернулось 16 записей.
- **Имя.** Команда отдаёт то же поле `name` из того же файла, который hook уже читает за доли миллисекунды. Вызов команды добавил бы около 75 мс синхронному `Stop` каждого хода. Кроме того, ему нужен абсолютный путь к бинарнику, потому что у сессий из IDE урезан PATH.

Поэтому живость и ключ остаются на `ps`, а имя — на файле.

## Action

Trigger: у живых сессий `list_sessions` отдаёт пустой `title`, то есть Claude Code сменил формат или место `sessions/<pid>.json`. Тогда hook берёт `name` из `claude agents --json` по своему `pid`, а файл остаётся запасным путём. Охват по каталогу здесь не мешает: hook наследует `CLAUDE_CONFIG_DIR` от своей сессии. Бинарник вызывается по абсолютному пути, не через PATH.

## Definition of Done

- [ ] hook берёт `name` из `claude agents --json`, при сбое команды — из файла; бюджет `deliver` (1,5 с) не нарушен
- [ ] `data-model.md` §sessions, строка `title`, называет новый источник
