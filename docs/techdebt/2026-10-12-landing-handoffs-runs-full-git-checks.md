# `landing_status.py --handoffs` runs every git check although handoffs need none of them

- **Next actor:** none
- **Closes when:** decision: автор — по проекту с десятками аудитов или по первому отказу /landing за 5 с в /seo status
- **Affects:** skills/landing/scripts/landing_status.py
- **Filed:** 2026-10-12
- **Source:** `97c64f5`
- **Postponed until:** 2026-12-29 — вне области пакета 022 (публикация репозитория), логику не меняет (revision 2026-12-15)

`--handoffs` проходит тот же `scan_project`, что и полный статус: `merge-base --is-ancestor`, `check-ignore` на каждый путь **Files:**, `git log` или `git diff` на каждый аудит. На передачу находок ни устаревание, ни нарушения путей не влияют (контракт `/landing` §Handoffs). `/seo status` вызывает `--handoffs` и `--next` подряд в общем бюджете 5 с (ADR-018): цена растёт с числом аудитов и путей, а при превышении `/seo` теряет блок передачи и печатает «не ответил за 5 с». На 2026-10-12 полный `seo_status.py` на пустом проекте отвечает за 0,43 с.

## Action

Передавать в `scan_project` признак «без проверок git» для `--handoffs` и пропускать `commit_relation`, `path_problem` и `changed_after`.

## Trigger

Проект с десятками аудитов, или `/seo status` впервые печатает «/landing недоступен — не ответил за 5 с».
