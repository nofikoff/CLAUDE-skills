# ADR-008: ADRs are selected by Affects globs in their header, by a script

- **Affects:** skills/docs-for-agents/scripts/adr_affects.py · skills/review2/scripts/review_run.py · skills/review2/references/hypotheses.md
- **Related:** [specs/004-adr-affects-selection](../../specs/004-adr-affects-selection/spec.md) · [ADR-002](adr-002-review-routing-static-table-no-llm-planner.md)

> Correction 2026-11-09: пакет 004 снят — agreed in 004, retired `8e3b3a0`; ссылка Related ведёт в историю git.

## Context

ADR доходил до review, плана и brainstorming только если модель сочла его относящимся к делу: digest `/review2` берёт ADR из `CLAUDE.md` и ссылок, «plausibly binding». ADR без ссылки из `CLAUDE.md` в review не попадал никогда, а два прогона одной ветки могли проверить разные решения.

## Decision

Строка `- **Affects:** <glob> · …` в шапке ADR и `skills/docs-for-agents/scripts/adr_affects.py match` выбирают ADR по путям diff, плана или tasks детерминированно; контракт поля — `skills/docs-for-agents/SKILL.md` §ADR contract.

## Consequences

- Positive: ADR, чей glob покрывает diff, становится гипотезой `adr:` в каждом review; результат повторяется байт в байт.
- Negative / trade-offs: корпус работает только после разметки; сквозной и неразмеченный ADR неотличимы, поэтому журнал разметки живёт у автора, и коллега без него увидит сквозные ADR заново.
- **Rejected: adrkit как инструмент.** Обязательный YAML frontmatter со `status`, имена `NNNN-`, нумерация «максимум плюс один» в обход get-id, а «проверка плана» сравнивает пути, не читая план.
- **Rejected: отдельный индекс `docs/adr/affects.yml`.** Второй дом для факта о самом ADR и merge-конфликт в одном файле на каждой ветке, добавившей решение.
- **Rejected: отбор по bounded context (строка `Context` в work-backend).** Контекст держит десятки ADR, и первый же diff в нём переполняет лимит гипотез; как подсказка для разметки контекст остаётся.
- **Rejected: метка `Affects: repo` для сквозных решений.** Третье состояние поля ради различия, которое отбору не нужно.
- **Rejected: glob с отрицанием.** Для вопроса «какие решения касаются этого файла» исключение не нужно, а грамматика усложняется у каждого парсера.
- **Rejected: выбор ADR моделью, как было.** Не воспроизводится и не видит ADR без ссылки — тот же довод, что в ADR-002 против LLM-планировщика.
- Follow-ups: разметка корпусов через `/docs-for-agents affects`; перенос грамматики `Affects` в `AdrFileParser` work-backend до первой строки там.
