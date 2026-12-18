# ADR-065: The private part is a separate git repository in `private/`, linked into the tree by symlinks

- **Affects:** .gitignore · hooks/harness_selftest.py · githooks/**
- **Related:** agreed in package 022 (public release of the repository); [ADR-064](adr-064-public-release-from-one-root-commit-history-in-private-archive.md)

## Context

Публичный репозиторий не должен нести то, что опознаёт автора или работодателя, а Claude Code должен по-прежнему загружать личные правила, приватные скиллы и сервер MCP с их обычных мест. Нужен способ держать эти файлы на прежних путях, не отслеживая их публичным git.

## Decision

Приватное содержимое лежит в `private/` — отдельном git-репозитории с приватным remote; на прежних местах стоят символические ссылки (`rules/private.md`, `skills/asana`, `mcp/gsheets`, `docs/specs/gsc-oauth-app.md`), каждая исключена явной строкой `.gitignore` без завершающего `/`.

## Consequences

- Positive: публичный клон просто не содержит этих файлов; ни одно публичное правило от них не зависит.
- Positive: загрузку через ссылку измерили 2026-12-16 на Claude Code 2.1.348: свежая сессия получила правило-ссылку и скилл-ссылку. Сервер MCP запускается по пути команды, его проверяют вызовом после переноса.
- Negative: для git ссылка — файл, поэтому `skills/asana/` с `/` на конце её не исключает, а `.git/info/exclude` перебивается разрешением `!/skills/`; строка нужна именно в `.gitignore`, без `/`.
- Negative: будущая версия Claude Code может перестать загружать через ссылки; самопроверка `hooks/harness_selftest.py` сообщает о битой ссылке, но не о незагруженной.
- **Rejected: второй git-каталог с `core.worktree=~/.claude`, отслеживающий только приватные пути.** Работает без ссылок, но две истории делят одно рабочее дерево, и любая команда git без `--git-dir` попадает не в тот репозиторий. Остаётся запасной схемой, если загрузка через ссылки пропадёт.
- **Rejected: строки исключения в `.git/info/exclude`.** Разрешение `!/skills/` в `.gitignore` их перебивает.
