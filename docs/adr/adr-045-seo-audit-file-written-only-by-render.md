# ADR-045: The audit file is written only by render, which measures again and takes only key, action type and action from the model

- **Affects:** skills/seo/scripts/seo_audit.py · skills/seo/scripts/audit_file.py · skills/seo/references/modes/audit.md
- **Related:** [ADR-021](adr-021-one-catalog-driven-audit-mode.md) · [ADR-022](adr-022-severity-capped-by-evidence-class.md)

## Context

Важность находки ограничена классом правила (ADR-022), а класс, источники и `remeasure` берутся из каталога. Если файл находок пишет модель, все эти поля держатся только на её аккуратности. Конкретное действие — какую ссылку куда поставить — требует чтения шаблонов проекта, поэтому его пишет модель (agreed in 011, retired `e81ff4a`).

## Decision

Файл находок пишет только `seo_audit.py render`: он заново выполняет `run` по тем же снимкам, сопоставляет по `key` присланный моделью список `{key, action_type, action}` и отказывает, если у находки нет действия или пришёл неизвестный `key`.

## Consequences

- Positive: важность, класс, источники, замер и таблица PageRank в файле совпадают с каталогом и снимками на момент записи — на этом держится потолок ADR-022.
- `render` переносит статусы файла той же даты и сохраняет строки со статусом не `open`, чьи находки пропали. Статус после правки модель меняет правкой файла, схему проверяет `seo_status.py`.
- Negative / trade-offs: один аудит выполняет замер дважды — в `run` и в `render`.
- **Rejected: модель пишет markdown файла целиком.** Важность и источники перестают быть гарантированы: скрипт проверил бы только форму.
- **Rejected: модель передаёт `render` весь JSON `run` вместе со своими действиями.** Важность и источники так сверить можно, а пропавшую или изменённую находку, замер и таблицу PageRank — нет.
- **Rejected: скрипт сам пишет и действие.** Конкретное действие требует чтения шаблонов проекта, а это работа модели.
