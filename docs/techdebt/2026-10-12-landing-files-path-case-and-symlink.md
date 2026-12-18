# A Files path that differs from git's by case or runs through a symlink never makes the audit stale

- **Next actor:** us
- **Closes when:** event: path_problem сверяет путь из Files с git в точном написании — `grep -q -- '--error-unmatch' skills/landing/scripts/landing_status.py`
- **Affects:** skills/landing/scripts/landing_status.py
- **Filed:** 2026-10-12
- **Source:** `97c64f5`
- **Postponed until:** 2026-12-29 — вне области пакета 022 (публикация репозитория), логику не меняет (revision 2026-12-15)

`path_problem` в `skills/landing/scripts/landing_status.py` принимает путь из **Files:**, если `(root / path).exists()`. На регистронезависимой ФС macOS это верно и для имени в другом регистре (`hero.astro` в аудите при `Hero.astro` в git), и для пути через symlink на каталог внутри корня. Дальше путь уходит в `git log` литеральным pathspec, который сравнивается с учётом регистра и не проходит через symlink: коммитов в файле git не видит, аудит молча не устаревает «по коммиту», и пометки «коммит не проверен» тоже нет. Проверено 2026-10-12 read-only вызовом `GIT_LITERAL_PATHSPECS=1 git log -1 -- skills/landing/skill.md` в `~/.claude` (`core.ignorecase=true`): пустой вывод, код 0.

## Action

В git-проекте считать путь «в дереве», только если git знает его в точном написании (`git ls-files --error-unmatch -- path` под литеральным pathspec); иначе — та же проверка по истории, а без неё нарушение. Вне git оставить `exists()`. Тест: путь в другом регистре и путь через symlink.

## Trigger

Первый аудит, написанный режимом `audit` (пакет 2), или первая правка `path_problem`.
