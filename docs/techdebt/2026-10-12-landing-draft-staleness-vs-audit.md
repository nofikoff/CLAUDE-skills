# A draft does not go stale when its audit is redone or the page changes

- **Next actor:** none
- **Closes when:** event: заведён пакет режима draft — `git log -1 --format=%h -- 'specs/*landing-draft*' | grep -q .`
- **Affects:** skills/landing/scripts/landing_status.py · skills/landing/references/contract.md
- **Filed:** 2026-10-12
- **Source:** `bd51b48`
- **Postponed until:** 2026-12-20 — пакет 021 трогает контракт `/landing` только в §Boundary, устаревание черновика не его область

`landing_status.py` считает файлы `docs/landing/drafts/<page>-<block>.md` и сверяет их имена. Содержимое и возраст черновика статус не читает ([`contract.md`](../../skills/landing/references/contract.md) §Layout, §Audit file). Аудит устаревает по дате и по коммиту, а черновик, написанный по находке старого аудита, остаётся в группе «черновик есть» и выпадает из «к черновику». Повторный аудит страницы это не меняет: автор не видит, что текст писался против страницы, которой уже нет.

Это отдано пакету 3 намеренно: формат файла черновика задаёт режим `draft`, а у пакета 1 нет шапки черновика, которую можно сравнить с аудитом.

## Action

В пакете 3 дать черновику шапку с датой и **Commit:** аудита, по находке которого он написан. `landing_status.py` сравнивает шапку с текущим аудитом страницы: аудит новее — черновик считается устаревшим, находка возвращается в группу «к черновику». Правило идёт в контракт (§Layout, группы находок) и в `test_landing_status.py`. Шапку разбирает статус, поэтому её формат фиксируется до первого настоящего черновика.

## Trigger

`/speckit-specify` для режима `draft` (пакет 3).
