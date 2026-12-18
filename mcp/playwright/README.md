# playwright — one Playwright MCP server for every session

Один сервер `@playwright/mcp` (версия закреплена в `package.json`) держит один браузер с постоянным профилем. Все сессии Claude Code подключаются к нему по HTTP. Правила работы для агента — `~/.claude/CLAUDE.md` §Playwright MCP.

## Layout

| Что | Где |
| --- | --- |
| LaunchAgent | `~/Library/LaunchAgents/local.claude.playwright-mcp.plist` |
| Endpoint | `http://localhost:8931/mcp`, user scope: `claude mcp get playwright` |
| Профиль Chrome | `~/.claude/playwright/profile` (секрет, gitignored); без входа в сам Chrome с 2026-12-05; прежний управляемый профиль сохранён рядом, его имя — в `rules/private.md` |
| Лог | `~/.claude/playwright/logs/server.log` |
| Hook «своя вкладка» | `~/.claude/hooks/playwright_own_tab.sh`, тест `hooks/tests/test_playwright_own_tab.sh` |
| Перенос cookies в профиль | `seed-profile.mjs` |

## Why one server

До 2026-11-07 каждая сессия запускала свой сервер stdio с `--isolated --storage-state <файл storageState>`. Cookies были общими только на старте. Вход, сделанный в одной сессии, другие не видели, и он пропадал вместе с сессией, если его не сохранить вручную. Один `--user-data-dir` на несколько серверов stdio невозможен: Chrome блокирует профиль, и вторая сессия получает `Browser is already in use`.

Измерено 2026-11-07 на 0.0.84 двумя и тремя MCP-клиентами (SDK 1.32.2) с `--shared-browser-context --user-data-dir`:

- cookie, поставленную клиентом A, клиент B читает сразу;
- cookie с `max-age` переживает перезапуск браузера: последний отключившийся клиент закрывает Chrome через несколько секунд, новый Chrome читает её из профиля;
- текущая вкладка у каждого клиента своя: 10 раундов одновременных переходов в двух вкладках прошли без единого конфликта;
- **новый клиент садится на вкладку 0, то есть на чужую**, а клиент, закрывший свою текущую вкладку, переходит на соседнюю. Обе ловушки закрывает hook: сначала `browser_tabs new`, и только потом остальные вызовы;
- `browser_close` в общем контексте возвращает ошибку.

Скриншот без явного имени файла сервер пишет в `.playwright-mcp/` первого root клиента, то есть проекта сессии (`outputDir()` в `playwright-core/lib/coreBundle.js`). `--output-dir` не задан намеренно: он свёл бы скриншоты всех проектов в один каталог.

`--host localhost` включает проверку заголовка `Host`: запрос с чужим `Host` получает 403. Это защита от DNS rebinding со стороны веб-страниц. Любой локальный процесс при этом может управлять браузером со всеми входами профиля.

## Operations

```sh
launchctl kickstart -k gui/$(id -u)/local.claude.playwright-mcp   # перезапуск
launchctl bootout gui/$(id -u)/local.claude.playwright-mcp        # остановить
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.claude.playwright-mcp.plist
```

- **Перезапуск сервера** сбрасывает у клиентов текущие вкладки. Hook этого не видит и снова потребует новую вкладку только после 20 минут простоя. Поэтому перезапускай сервер, когда браузером никто не пользуется.
- **Обновление версии:** поменять версию в `package.json`, выполнить `npm install`, перезапустить. Профиль пишет та сборка Chrome, которая установлена в системе (`--browser chrome`), а не Playwright.
- **Смена версии node в nvm** ломает пути в plist: в нём абсолютный путь к `node`. После смены поправь `ProgramArguments` и `PATH`.
- **Восстановить профиль из storageState** (только при остановленном сервере, профиль заблокирован):
  `node seed-profile.mjs <storage-state.json> ~/.claude/playwright/profile`. Скрипт не ходит в сеть: localStorage пишется со страницы-заглушки нужного origin.
- Сессии, открытые до переключения, держат старую запись stdio до своего перезапуска.
- **Профиль, вошедший в сам Chrome рабочим аккаунтом, становится управляемым** («Your profile is managed by <домен организации>»): кнопки выхода нет, синхронизация заблокирована политикой. Выход из такого профиля — только новый профиль: `bootout`, переименовать `profile`, `bootstrap`, Chrome создаст пустой. Так сделано 2026-12-05.
