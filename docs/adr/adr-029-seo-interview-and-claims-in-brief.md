# ADR-029: The interview and the claims register live in the brief, tracked in git

- **Affects:** skills/seo/scripts/brief_file.py · skills/seo/scripts/seo_article.py · skills/seo/scripts/seo_status.py · skills/seo/references/contract.md · skills/seo/references/modes/article.md
- **Related:** [specs/013-seo-article-mode](../../specs/013-seo-article-mode/spec.md) · [ADR-015](adr-015-practice-knowledge-from-per-page-interview.md)

> Correction 2026-11-09: пакет specs/013-seo-article-mode снят — agreed in 013, retired `0ad7ff5`; ссылка Related ведёт в историю git (`restore.sh 013`).

## Context

ADR-015 требует брать практику из интервью по странице с источником `manual` и датой. Протокол проверки цитат (дословная цитата, адрес, копия в архиве, статус, дата) в nx-p жил в локальной заметке: ни следующая сессия, ни другая машина, ни рабочая копия его не видят, а библиографию черновика не к чему привязать.

## Decision

`Interview` и `Claims` — разделы brief `docs/seo/briefs/<cluster>.md`, файл лежит в git и дописывается по одной строке через Edit.

## Consequences

- Positive: шаг страницы считается по файлам: обязательный блок без ответа держит шаг `interview`, ни одного утверждения `confirmed` — шаг `claims`; `check-draft` связывает каждый пункт библиографии с утверждением `confirmed`.
- Positive: ответы лежат рядом с вопросами страницы (`Questions.source = interview:<id>`), и другая страница берёт их из того же файла.
- Negative: в git попадают ответы автора. Туда идёт только разрешённое к записи, без имени, контактов, адреса и данных аккаунтов; файл запретных строк `deny.txt` и скан email и телефонов ловят это перед записью и перед commit, но попавшее в историю остаётся в ней.
- **Rejected: `docs/_local/seo/interviews/` вне git.** Рабочая копия не получает каталог сама, другая машина не получает вовсе, а шаг страницы нельзя вычислить по файлам, которых нет у читающей сессии.
- **Rejected: отдельный `docs/seo/interviews/` в git.** Второй файл на страницу со своей грамматикой и своим сроком устаревания; связь вопроса с ответом пересекает файлы, и шаг считают два разборщика вместо одного.
- **Rejected: работа без реестра утверждений, источники только в библиографии черновика.** Черновик не показывает, какая цитата проверена, когда и чем, а `check-draft` не может отличить проверенный пункт от вписанного по памяти.
