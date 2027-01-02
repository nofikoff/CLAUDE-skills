# ADR-070: Quick review raises its hypothesis ceiling by itself on a spec package plus escalation, and the ceiling is also a floor

- **Affects:** skills/review2/SKILL.md · skills/review2/scripts/review_run.py · skills/review2/references/hypotheses.md · skills/review2/references/common.md
- **Related:** [ADR-001](adr-001-deep-review-hypotheses-over-category-finders.md) · [ADR-031](adr-031-quick-review-runs-code-review-as-second-finder.md) · [ADR-034](adr-034-review2-escalation-trigger-computed-by-init.md)

## Context

Deep на рабочем проекте 2027-01-01, 49 агентов: 2 из 31 находки дали гипотезы, и одна из них — потерянное сообщение руководителю — единственный дефект уровня Medium в поведении, остальные Medium касались тестов и комментариев. Quick проверяет 6 гипотез требований против 12 у deep, а deep запускает только автор. Потолок без пола к тому же позволял не отправить ни одной: 2026-11-04 quick проверил 0 из 11 совпавших ADR.

## Decision

Quick проверяет до 12 гипотез требований и отдаёт их извлечение отдельному extractor, когда у ветки есть пакет spec, сработала эскалация и нет явного `prev`; в quick и deep `render` отказывает и тогда, когда проверено меньше, чем помещается в лимит.

## Consequences

- Positive: `/orchestrate-plan` получает расширение в первом раунде без правок, второй раунд идёт с `prev` и не дорожает.
- Positive: условие пересчитывает `render` по данным прогона, поэтому забытое расширение — отказ с указанием, что запустить, а не молчаливая потеря.
- Negative / trade-offs: quick дорожает на extractor и до 3 checker; оценка по числу агентов, в деньгах не измерено. Польза опирается на один разобранный прогон.
- Negative / trade-offs: extractor quick собирает digest сам, второй раз после reader: ждать reader значило бы добавить последовательный проход.
- Negative / trade-offs: триггер, который оценила session (доступ, деньги, связь модулей), расширяет прогон, только если записан в `escalation`.
- **Rejected: отдельный режим `/review2-full hypotheses`.** Его надо вспомнить и набрать, а все условия для него `init` уже считает.
- **Rejected: рекомендация автору вместо запуска.** Рекомендация deep уже стоит в той же квитанции; вторая рядом читается как шум, а цена расширения на порядок ниже deep.
- **Rejected: 12 гипотез в каждом quick.** На малом diff или без spec гипотезы берутся из самого diff, и checker повторяет работу reader.
- Negative / trade-offs: пол считает сумму, а не долю ADR. Гипотезы spec могут занять весь лимит, и «ADR по путям» покажет 0 проверенных без отказа.
- Negative / trade-offs: если код ветки с новым пакетом несёт trailer только чужого пакета, выбран будет чужой; расширение при этом сработает.
- **Rejected: пол без исключения.** Checker, который не ответил дважды, лишил бы автора всего отчёта; запись `returned: false` прощает две гипотезы, которые он держал, и не больше.
- **Rejected: пол для доли ADR.** При заполненном лимите отказ невыполним: ещё три вердикта превысят потолок, а выбросить оплаченные значит проверить меньше.
- **Rejected: общая нумерация `H` у reader и extractor.** `render` сопоставляет вердикт по id, и extractor, запущенный после отказа, получал вердикты чужих `H1…`, security тоже; поэтому у extractor в quick свой префикс `E`.
- **Rejected: новые проверки без флага `init`, как в ADR-034.** Там отказ исправим по старому тексту скилла, а здесь session со старым текстом не знает про extractor и передаёт отказ как итог.
- **Rejected: пакет по номеру в имени ветки.** Номер указывал на чужой пакет; берётся trailer `Spec:` своих коммитов с кодом, затем пути diff.
