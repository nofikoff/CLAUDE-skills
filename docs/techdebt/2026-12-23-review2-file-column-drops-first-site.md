# The File column of a review report drops the first site of a finding

- **Next actor:** us
- **Closes when:** event: `site()` складывает `file:line` с `sites` — `! grep -q 'sites = r.get("sites") or' skills/review2/scripts/review_run.py`
- **Affects:** skills/review2/scripts/review_run.py · skills/review2/references/report.md
- **Filed:** 2026-12-23
- **Source:** `/review2-full deep` на work-backend, 2026-12-23

## Context

[`report.md`](../../skills/review2/references/report.md) §Finding fields задаёт `file`, `line` как первое место, а `sites` как **остальные**. `site()` в `review_run.py` берёт `sites`, а к `file:line` обращается, только если `sites` пуст. Поэтому у находки с несколькими местами главное место пропадает из «Сводной таблицы» и из заголовка раздела. В прогоне 2026-12-23 строка о пароле в Sentry показывала один `routes/internal.php:174`, а главное `routes/api.php:99` осталось только в тексте.

`/review-fix` и цикл исправлений `/orchestrate-plan` читают место из этой колонки, и правка может обойти главный файл.

## Action

- `site()` возвращает `file:line`, затем `sites` без повторов. Часть агентов кладёт первое место и в `sites`, поэтому повтор убирается по нормализованному пути.
- Строка 1486 нормализует только `sites`: `file` с абсолютным путём пройти тем же `paths.site`.
- Тест на находку с `file` и непустым `sites`.
