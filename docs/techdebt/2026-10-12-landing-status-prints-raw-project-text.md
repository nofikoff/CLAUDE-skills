# The /landing and /seo statuses print project text without stripping control characters

- **Next actor:** none
- **Closes when:** decision: автор — по статусу на чужом репозитории или по правке Report.violation
- **Affects:** skills/landing/scripts/landing_status.py · skills/seo/scripts/seo_status.py
- **Filed:** 2026-10-12
- **Source:** `97c64f5`
- **Postponed until:** 2026-12-29 — вне области пакета 022 (публикация репозитория), логику не меняет (revision 2026-12-15)

`landing_status.py` печатает значения из файлов аудита как есть: `Commit:`, `Date:`, пути из **Files:** в нарушениях, поле `problem` в `--handoffs`; `seo_status.py` повторяет `problem` в блоке «Передано из /landing». ESC-последовательность в аудите из чужого репозитория управляет терминалом, а вывод статуса модель печатает дословно и читает как контекст. Тот же приём есть в существующем коде `/seo`, поэтому серьёзность низкая.

## Action

Заменять управляющие символы и обрезать длину значения в `Report.violation` и при печати блока передачи — в обоих скриптах, они копии друг друга (ADR-017).

## Trigger

Статус запускается на репозитории, который автор не писал сам, или следующая правка `Report.violation`.
