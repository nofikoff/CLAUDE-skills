# Data Model: Deferred Task Journal

`~/.claude/deferred/` (`0700`, вне белого списка `.gitignore`; `LATER_HOME` подменяет каталог в тестах):

```text
config.json          notify: argv отправителя, текст идёт на stdin
tasks/<id>.md        задачи
journal.db           состояние, SQLite
heartbeat            конец последнего успешного прохода и число сообщений, не ушедших за сутки
runs/<run>/          data.txt, prompt.txt, answer.json, stderr.txt; хранится 90 дней
logs/                вывод launchd
```

## Task file

Формат — [contracts/task-file.md](contracts/task-file.md). Имя файла — id: `[a-z0-9-]`, 3–60 символов.

## Table state

| Колонка | Смысл |
|---|---|
| `id` | задача |
| `status` | `paused`, `active`, `done`, `stopped`, `cancelled` |
| `activated_at`, `activated_run` | сроки раньше этого времени не выполняются; запуски до этого номера срок не закрывают |
| `resumed_run` | попытки считаются после этого номера: по номеру, а не по времени, чтобы перевод часов не дал лишних |
| `fail_since`, `fail_dues` | серия сбойных сроков; успех обнуляет |
| `transient_since`, `transient_told` | начало ожидания FR-010b и факт сообщения |
| `attention_kind`, `attention_told` | исход, о котором уже сообщено, и когда |
| `reason` | почему остановлена, для списка |

Переходы: `paused → active → done | stopped | cancelled`; `stopped → active` через `resume` или успешную суточную пробу; `cancelled` и `done` конечны.

## Table runs

`id`, `task`, `due`, `due_key`, `lane`, `started`, `ended`, `outcome`, `verdict`, `summary`, `cost`, `session`, `report`. `due_key` — местные дата и время срока: смена часового пояса не даёт второго запуска.

`outcome`: пусто — идёт; `ok`; `attention` (нужен автор, непонятно, устаревший источник); `failed`; `interrupted`; `transient`. Попыткой считаются все, кроме `transient`. Срок закрыт, если есть `ok` или `attention` либо попытки исчерпаны.

## Table messages

`id`, `created`, `task`, `text`, `sent`, `tries`, `next_try`. Сообщение пишется в одной транзакции с окончанием запуска.

## Table meta

`digest`, `purged` — время последней сводки и чистки; `broken:<id>` — что не так с файлом задачи, пока он не исправлен.
