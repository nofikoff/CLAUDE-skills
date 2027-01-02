# Implementation Plan: Deferred Task Journal

**Branch**: `main` | **Date**: 2027-01-02 | **Spec**: [spec.md](./spec.md)

## Summary

Skill `later` со скриптом на системном Python и один LaunchAgent. Проход launchd короткий: отметка жизни, отправка сообщений, запуск рабочих процессов двух очередей. Рабочий процесс записывает запуск, собирает данные командой, отдаёт их Claude в строгом режиме, пишет отчёт и сообщение ([research.md](research.md)).

## Technical Context

**Language/Version**: Python 3.9, stdlib

**Primary Dependencies**: Claude Code CLI 2.1.358, launchd

**Storage**: markdown-файлы задач, SQLite ([data-model.md](data-model.md))

**Testing**: `unittest` под `/usr/bin/python3` с подставными `claude`, отправителем и временным `LATER_HOME`; время передаётся аргументом

**Target Platform**: macOS, один Mac

**Project Type**: CLI и фоновая служба

**Performance Goals**: проход без наступивших задач — меньше 2 секунд

**Constraints**: имена проектов, хостов и людей не попадают в отслеживаемые файлы

**Scale/Scope**: десятки задач, до ста запусков в день

## Constitution Check

- I. Live configuration: всё на `main`; строка в `CLAUDE.md` и правка `/close` появляются после установленного запускателя, иначе агенты ставили бы задачи в пустоту.
- II. Skill один, в `skills/later/`.
- III. Формат задачи и CLI описаны в `contracts/`, SKILL.md на них ссылается; при `/speckit-retire` они переезжают в `skills/later/references/`.
- IV, V, VI: соблюдены. VII: `allowed_paths` — корни белого списка.

Нарушений нет.

## Project Structure

### Documentation (this feature)

```text
specs/024-deferred-task-journal/
├── spec.md  plan.md  research.md  data-model.md  quickstart.md  tasks.md
├── contracts/{task-file,cli}.md
└── checklists/{requirements,safety}.md
```

### Source Code (repository root)

```text
skills/later/
├── SKILL.md
├── scripts/
│   ├── later.py            # CLI и LaunchAgent
│   ├── later_task.py       # разбор и проверка файла, сроки
│   ├── later_store.py      # SQLite, переходы состояний, сообщения
│   └── later_run.py        # проход, очереди, процессы, Claude, отчёт
└── tests/test_later.py
hooks/harness_selftest.py   # строка о молчащем запускателе
docs/adr/adr-071-deferred-tasks-one-journal-one-runner.md
```

**Structure Decision**: четыре модуля по причине изменения: формат, состояние, выполнение, команды автора.
