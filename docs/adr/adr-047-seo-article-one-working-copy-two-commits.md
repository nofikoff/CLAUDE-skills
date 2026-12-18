# ADR-047: /seo article works in one working copy from the first write and commits twice

- **Affects:** skills/seo/references/modes/article.md · skills/seo/scripts/brief_file.py · skills/seo/scripts/seo_status.py
- **Related:** [ADR-028](adr-028-seo-article-draft-in-project-format.md)

## Context

Основная копия nx-p может стоять на чужой ветке с чужими правками, а worktree от `main` не видит её незакоммиченных файлов. `/seo` автор запускает из основной копии, поэтому новая сессия должна найти начатую страницу в другом worktree. С 2026-11-08 (`e4375a7`) worktree создаётся только после «да» автора, на «нет» статья пишется в текущей копии (agreed in 013, retired `0ad7ff5`).

## Decision

Рабочая копия выбирается до первой записи в `docs/seo/`; commit 1 — brief, черновик и статус карты, commit 2 — только перемещение черновика; `next` и статус ищут файлы страницы во всех worktree проекта.

## Consequences

- Positive: `git show -M --stat` второго commit показывает переименование 100%, то есть черновик был в git и в git же перемещён.
- Negative / trade-offs: `docs/_local/seo/` вне git, поэтому процедура копирует его в worktree и снимки выдачи обратно сама.
- **Rejected: писать в основную копию и копировать в worktree на переносе.** Две копии файлов, а после слияния неотслеживаемые копии конфликтуют с закоммиченными.
- **Rejected: один commit в конце.** Черновик ни разу не был в git, и «перемещение без правок» нечем проверить.
- **Rejected: сразу commit brief в ветку интеграции.** Режим не сливает ветки: ни merge, ни push.
- **Rejected: указатель на worktree в `docs/_local/`.** Второй источник правды о том, где лежат файлы страницы.
