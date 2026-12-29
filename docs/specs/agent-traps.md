# Agent traps in ~/.claude

- **Maintainer:** —
- **Code:** whatever each entry names

## Purpose

Где агенты ошибаются здесь систематически: проверка зелёная, а проверяет не то. Одна запись — одна ловушка, со способом не попасться.

## Contract

### Configured effort is not `settings.json` → `effortLevel`

`modelSettings.<model id>.effortLevel` перебивает глобальный `effortLevel` для этой модели. 2026-11-08 у автора глобальный `xhigh`, а для `claude-opus-5-5` задан `high`, и 12 открытых сессий Opus шли на `high`. Сравнение фактического effort с голым `effortLevel` сообщило бы расхождение в каждой из них. Настроенный effort — `modelSettings.<model>.effortLevel`, иначе `effortLevel`; так читает `configured_effort` в `hooks/usage.py`. Строка `harness self-test` («effortLevel xhigh configured») называет только глобальное значение.

### An isolated `claude -p` run does not load the rules under test

С `--setting-sources project` файлы `CLAUDE.md` и `.claude/rules/` рабочей папки в контекст не попадают, и ошибки нет. Сравнение двух вариантов правила тогда измеряет один и тот же пустой контекст и честно показывает «разницы нет» (прогоны 2026-12-28). Текст правила передаётся через `--append-system-prompt-file`. До прогонов каждый вариант доказывается кодовым словом: оно вписано в файл, и модель должна его назвать.

### `python3 -m http.server` hides an orphan page

Каталог без `index.html` он отдаёт листингом с кодом 200, и листинг ссылается на вложенные страницы. На приёмке `/seo map` 2026-10-10 сирота из-за этого перестала быть сиротой, и сверка промолчала. Фикстурный сайт для `site_crawl.py` поднимается сервером без листинга каталогов; так делают тесты — свой обработчик `BaseHTTPRequestHandler` под `ThreadingHTTPServer` (`skills/seo/tests/test_site_crawl.py`).
