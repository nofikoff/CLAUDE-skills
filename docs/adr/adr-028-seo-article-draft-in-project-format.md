# ADR-028: An article draft is written in the project's content format and moves into the project unchanged

- **Affects:** skills/seo/scripts/draft_file.py · skills/seo/scripts/seo_article.py · skills/seo/references/modes/article.md · skills/seo/references/article-form.md
- **Related:** [specs/013-seo-article-mode](../../specs/013-seo-article-mode/spec.md) · [ADR-013](adr-013-one-seo-skill-not-a-family.md)

> Correction 2026-11-09: пакет specs/013-seo-article-mode снят — agreed in 013, retired `0ad7ff5`; ссылка Related ведёт в историю git (`restore.sh 013`).

## Context

Формат контента nx-p — Markdown с HTML-блоками: вопросы в `<details>`, библиография `<ol>` с `id`, таблицы с `<caption>`, которых Markdown не даёт. Черновик в нейтральном формате скилла пришлось бы переписывать при переносе: каждая таблица, список источников и блок вопроса правятся руками, и ошибку переписывания находят гейты проекта уже после «да» автора.

## Decision

Черновик пишется сразу в формате контента проекта в `docs/seo/drafts/<slug>.md`, а перенос в проект — перемещение файла без правок отдельным commit.

## Consequences

- Positive: `git show -M --stat` commit переноса показывает одно переименование со сходством 100%, поэтому «перенос без правок» проверяется командой, а не словом модели.
- Positive: `check-draft` и гейты проекта проверяют один и тот же текст; расхождения между «черновиком» и «страницей» нет.
- Negative: скилл читает формат проекта: части находит по положению заголовков, а не по именам, и пока формат проекта не прочитан на шаге Precedence, черновик не пишется.
- Negative: падение гейтов после перемещения отменяет перемещение до commit; правка идёт в `docs/seo/drafts/` отдельным commit с проверкой и «да».
- **Rejected: нейтральный Markdown скилла с конвертацией при переносе.** Конвертация — второй текст страницы: diff переноса перестаёт быть переименованием, а ошибка видна только сборке проекта.
- **Rejected: писать черновик сразу в каталог контента проекта.** Файл сайта меняется до проверки и «да», а режим перестаёт трогать сайт только перемещением; `check-draft` теряет способ отличить черновик от опубликованной статьи.
