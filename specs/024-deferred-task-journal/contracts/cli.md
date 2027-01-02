# Contract: later.py

`/usr/bin/python3 ~/.claude/skills/later/scripts/later.py <команда>`. Коды: `0` — сделано, `1` — отказ с причиной в stderr, `2` — неверный вызов.

| Команда | Что делает |
|---|---|
| `add FILE [--paused] [--replace]` | проверяет файл, копирует в `tasks/`, печатает первый срок; `--replace` сбрасывает серию сбоев и не трогает историю |
| `list [--all]` | задачи с проектом, сроком, последним исходом; `--all` — с выполненными и отменёнными |
| `show ID` | файл, последние запуски, отчёты |
| `rehearse ID` | выполняет задачу сейчас, печатает вывод; в журнал и чат не пишет |
| `activate ID` / `cancel ID` / `resume ID` | `paused → active` / любое незавершённое `→ cancelled` / `stopped → active` с новым набором попыток |
| `status` | запускатель, неотправленные сообщения, идущие запуски |
| `install` / `uninstall` | LaunchAgent `local.claude.deferred` |
| `tick`, `work LANE` | внутренние: проход launchd и рабочий процесс очереди |
