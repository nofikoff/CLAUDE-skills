# Contract: task file

```markdown
---
title: Запреты применяются и не мигают
project: /abs/path/to/repo
kind: check
when: once 2027-01-03 18:45
fresh: /abs/path/to/source.log 26h
report: docs/_local/deferred
origin: сессия <id>, проверка после выкладки пакета 015
---

## Collect
ssh host 'read-only command'

## Norm
До 5 анкет в час.

## Instructions
Что ещё учесть в выводе.
```

| Поле | Значение | По умолчанию |
|---|---|---|
| `title` | одна строка для списка и сообщения | обязательно |
| `project` | абсолютный путь, рабочая директория команд | обязательно |
| `kind` | `check` — сбор и вывод Claude; `command` — только команда | обязательно |
| `when` | `once YYYY-MM-DD HH:MM` · `daily HH:MM[,HH:MM]` · `weekly mon HH:MM` · `every Nh`; время местное | обязательно |
| `origin` | кто поставил и зачем | обязательно |
| `from`, `until` | `YYYY-MM-DD`, окно включительно, не для `once` | — |
| `timeout` | минуты на каждый шаг | 10 |
| `attempts` | попыток на срок | `check` 2, `command` 1 |
| `budget` | USD на запуск, только `check` | 1 |
| `model` | модель, только `check` | `sonnet` |
| `lane` | `short` или `long` | `short` |
| `attention_exit` | коды выхода «нужен автор», только `command` | — |
| `self_reporting` | `yes` — команда пишет автору сама | `no` |
| `fresh` | файл и наибольший возраст в часах | — |
| `report` | папка отчётов, относительно `project`; в git-репозитории обязана быть игнорируемой | `docs/_local/deferred` |

Разделы: `check` требует `## Collect` и `## Norm`, `## Instructions` по желанию. `command` требует `## Command`, `## Rehearse` по желанию. Разделы команд выполняет `/bin/bash -euo pipefail` в `project`.

Окружение команд: `LATER_TASK`, `LATER_DUE` (ISO со смещением), `LATER_DUE_DATE` (местная дата), `LATER_DUE_UTC_DATE`, `PATH` с Homebrew, `~/.local/bin` и текущим node.

- Секрет в файл задачи не пишется: команда берёт его сама там, где он лежит.
- `Collect` печатает только нужное для вывода: его вывод читает Claude и хранит папка запуска.
- Код 255 у `Collect` — сервер недоступен, попытка не расходуется.
