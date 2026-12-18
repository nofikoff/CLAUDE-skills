# ADR-034: Quick review counts the path half of its escalation trigger in init, and render checks the second finder's skip reason against the run

- **Affects:** skills/review2/SKILL.md · skills/review2/scripts/review_run.py · skills/review2/references/report.md · skills/review2/references/common.md
- **Related:** [ADR-031](adr-031-quick-review-runs-code-review-as-second-finder.md) · [ADR-032](adr-032-quick-review-second-finder-target-run-data-guards.md) · [ADR-012](adr-012-skill-scripts-run-on-system-python-3-9.md)

## Context

С ADR-031 от триггера эскалации quick зависит второй finder, а триггер решала session по именам файлов. 2026-11-05, work-admin, сессия `89fcd60f`: коммит из одной миграции с `DB::table()->update()`, эскалация не включена; второй finder не пропал только из-за явного `prev`. Защита `render` (ADR-032) принимала `skipped` с любой непустой причиной. Решено в пакете specs/015.

## Decision

`init` по списку путей scope считает `source_files` во всех режимах и в quick — `escalation_auto` (больше 20 исходных файлов, путь миграции); `render` считает эскалацию от строки session или от этих причин, строит или дополняет строку сам и при эскалации пропускает `skipped` только с причиной `повторный прогон с prev` при явном `prev`.

## Consequences

- Positive: пропущенная миграция больше не убирает второй finder молча — отчёт не собирается, пока session его не запустит, и отказ выполним в том же прогоне.
- Positive: одно определение исходного файла для ступени §Scale, ворот и шардинга `/review2-full` и порога эскалации.
- Negative / trade-offs: классификатор знает только путь — каталог `migrations` с заметками считается миграцией, `build/` с настоящим кодом выпадает из счёта; цена ложного срабатывания — один проход второго finder. Auth, payments, access control, crypto и «3+ модуля» остаются суждением session без проверки.
- **Rejected: отказ «`escalation` пуст при механическом триггере», как предлагал techdebt.** `render` строит ту же строку из причин `init` сам; отказ стоил бы session лишнего круга и ничего бы не поймал.
- **Rejected: только текст `SKILL.md`, без кода.** Остаётся то самое суждение, которое пропустило миграцию в `89fcd60f`.
- **Rejected: список расширений и префиксов миграций в `roles.json`.** Его потребитель — один `init`, а границы классификатора держат тесты рядом с кодом.
- **Rejected: новый флаг `init` или версия `run.json` для новых проверок.** По той же причине, что в ADR-032: версия не различает, знает ли текст скилла о поле. Ворота — само поле: проверки идут, только когда `escalation_auto` — список.
- **Rejected: отказ только на причину `нет триггера эскалации`.** Обходится любой другой формулировкой; поэтому причина сверяется с фактами, а `scope не передаётся в /code-review` убрана — Step 3 передаёт цель для каждого scope.
