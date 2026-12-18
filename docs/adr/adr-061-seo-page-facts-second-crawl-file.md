# ADR-061: Page facts are a second file of the same crawl, not columns of the links snapshot

- **Affects:** skills/seo/scripts/site_crawl.py · skills/seo/scripts/pages_file.py · skills/seo/scripts/seo_audit.py · skills/seo/scripts/audit_measures.py · skills/seo/references/contract.md
- **Related:** [ADR-046](adr-046-internal-redirect-is-a-crawl-row.md) · [ADR-021](adr-021-one-catalog-driven-audit-mode.md) · [ADR-026](adr-026-seo-site-is-a-set-of-hosts.md)

## Context

Группа `link-preview` (пакет 020) судит факт страницы — её `og:image` и свойства картинки, — а снимок обхода `YYYY-MM-DD-links.csv` хранит строку на ссылку. ADR-046 отверг отдельный файл редиректов словами «контракт пишет обход одним файлом»; та формулировка писалась о рёбрах графа.

## Decision

Обход тем же проходом пишет второй файл `YYYY-MM-DD-pages.csv` — строка на HTML-страницу с ответом 200, разборщик `pages_file.py`; снимок ссылок остаётся одним файлом с прежним заголовком, оба файла пишутся вместе или ни один.

## Consequences

- Positive: читатели снимка ссылок не меняются; следующие on-page правила (`title`, `description`, `canonical`) ложатся колонками в файл страниц.
- Аудит берёт файл страниц только той же даты, что выбранный снимок ссылок, и судит его свежесть тем же `CRAWL_MAX_AGE_DAYS`; нет файла — группа пропускается с причиной, а `freshness --group link-preview` называет обход несвежим.
- Negative / trade-offs: два файла одной даты должны оставаться согласованными, и запись одного без другого — дефект обхода.
- **Rejected: колонки в `links.csv`.** Тот же довод, что у ADR-046 против `final_url`: заголовок меняется всем читателям, а факт страницы повторяется на каждой её ссылке.
- **Rejected: отдельный скрипт, который запрашивает страницы снимка повторно.** Двойной трафик на тот же сайт и второй срок свежести, который аудиту пришлось бы сверять с первым.
