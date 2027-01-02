---

description: "Task list for the deferred task journal"
---

# Tasks: Deferred Task Journal

**Input**: Design documents from `/specs/024-deferred-task-journal/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/

**Tests**: нужны: повтор и молчание видны только на подставном времени и подставном Claude.

## Phase 1: Foundational

- [x] T001 Разбор и проверка файла задачи, сроки, перевод часов в skills/later/scripts/later_task.py по contracts/task-file.md
- [x] T002 Состояние, попытки, серии, сообщения в skills/later/scripts/later_store.py по data-model.md

## Phase 2: User Story 1 - Проверка на дату выполняется без автора (Priority: P1)

- [x] T003 [US1] Сбор, Claude, отчёт, сообщение в skills/later/scripts/later_run.py
- [x] T004 [US1] Тесты: один запуск разовой задачи, догоняющий запуск, «норма» молчит, «нужен автор» пишет в skills/later/tests/test_later.py

## Phase 3: User Story 2 - Сбой не повторяется молча (Priority: P1)

- [x] T005 [US2] Предел времени с деревом процессов, прерванный запуск, временные отказы, повторная отправка в skills/later/scripts/later_run.py
- [x] T006 [US2] Тесты этих путей в skills/later/tests/test_later.py

## Phase 4: User Story 3 - Повторяющиеся команды (Priority: P2)

- [x] T007 [US3] Две очереди, окно, свежесть источника, коды «нужен автор», остановка и суточная проба
- [x] T008 [US3] Тесты этих путей в skills/later/tests/test_later.py

## Phase 5: User Story 4 - Автор видит и отменяет (Priority: P2)

- [x] T009 [US4] Команды contracts/cli.md и LaunchAgent в skills/later/scripts/later.py
- [x] T010 [US4] skills/later/SKILL.md
- [x] T011 [US4] Строка о молчащем запускателе в hooks/harness_selftest.py и hooks/tests/test_harness_selftest.sh
- [x] T012 Независимый review кода и исправления: 12 дефектов, тесты в классе `Runaway`

## Phase 6: Rollout

- [x] T013 Установить службу, пройти quickstart.md §2–4: 2027-01-02, одно сообщение дошло, повтора нет
- [x] T014 Поставить две проверки после выкладки: 2027-01-03 и 2027-01-09…14; обе отрепетированы
- [x] T015 Перенести ежедневную проверку crypto, затем YouTube, в порядке FR-021
- [x] T016 Правило в CLAUDE.md §Autonomy, шаг в skills/close/SKILL.md, строка в .claude/CLAUDE.md, ADR-071
- [ ] T017 SC-001…SC-003, SC-005: задача журнала `journal-first-month`, 2027-02-02; SC-004 — по ответам агентов, затем `/speckit-retire 024`
