# ADR-012: Skill scripts stay importable on the system Python 3.9

- **Affects:** skills/review2/scripts/review_run.py · skills/docs-for-agents/scripts/adr_affects.py · skills/docs-for-agents/scripts/docs-doctor.py · skills/speckit-revision/scripts/revision.py · skills/docs-for-agents/scripts/techdebt_header.py
- **Related:** [specs/003-fix-hypothesis-verdicts](../../specs/003-fix-hypothesis-verdicts/spec.md) · [specs/004-adr-affects-selection](../../specs/004-adr-affects-selection/spec.md) · [ADR-008](adr-008-adr-selection-by-affects-globs.md)

> Correction 2026-11-09: пакет 003 снят — agreed in 003, retired `5020393`; ссылка Related на 003 ведёт в историю git.

> Correction 2026-11-09: пакет 004 снят — agreed in 004, retired `8e3b3a0`; ссылка Related на 004 ведёт в историю git.

## Context

Скрипты skills запускаются как `python3`, а на macOS это может быть системный `/usr/bin/python3` 3.9. Два пакета споткнулись об одно и то же: `int | None` в dataclass ронял импорт `adr_affects` на 3.9 (review 2026-10-03), а план 003 предлагал отказ по версии в `render`, который отменил бы деградацию отбора ADR из FR-015b пакета 004.

## Decision

Скрипты под `skills/` импортируются и выполняют основную работу на Python 3.9; то, что требует более новой версии, деградирует на уровне функции с пояснением в выводе, а не отказом запуска.

## Consequences

- Positive: review, `docs-doctor` и `init` работают на любом `python3` машины; отбор ADR и раздел 9 `docs-doctor` на 3.9 пропускаются с причиной в отчёте.
- Negative: синтаксис ограничен 3.9 — без `X | None` в аннотациях, `match`, `slots=`; это проверяют только тесты на настоящем `/usr/bin/python3`, которые пропускаются там, где его нет.
- **Rejected: проверка версии в `main()` с отказом.** Делает недостижимой деградацию, которую требует FR-015b пакета 004: review на старом Python не должен прерываться.
- **Rejected: `from __future__ import annotations` вместо `Optional`.** `review_run` загружает `adr_affects` через `spec_from_file_location` без записи в `sys.modules`, а `dataclasses` ищет строковую аннотацию в `sys.modules[cls.__module__]` и падает.
