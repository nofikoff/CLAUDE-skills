# The 20-file finder shard cap is not derived from measurements

- **Next actor:** none
- **Closes when:** decision: автор — по первому deep на diff больше 20 source-файлов
- **Affects:** skills/review2/scripts/roles.json · skills/review2/scripts/review_run.py · skills/review2/references/common.md
- **Filed:** 2026-09-19
- **Source:** `ab506e9`
- **Postponed until:** 2026-12-29 — вне области пакета 022 (публикация репозитория), логику не меняет (revision 2026-12-15)

На diff больше 20 source-файлов deep и final режут finder одной специализации через `review_run.py shard`: не больше 20 файлов на группу, не больше 5 групп, после 100 файлов группы растут, а не множатся ([`common.md`](../../skills/review2/references/common.md) §Scale, с `aa36988`, 2026-09-26). Долг заводился на «split by module» без границы; граница появилась, но число задано, а не выведено: живого `deep` после неё не было (`74fda41`).

## Measured

`/review2-full deep since 52cf4edc` на ветке `rbac` work-backend, 2026-09-19, до границы: 250 source-файлов, 14 finder на `reviewer sonnet high`. List-price по [`docs/subagent-routing.md`](../subagent-routing.md) §Cost, пересчитано по transcript сессии `3af36a1d`:

- медиана finder — $1.26, порог SC-003 — $2.09;
- Bug Hunter «Http/Console/migrations» — $2.58 за 84 turns, Bug Hunter «Authorization/Identity core» — $2.52 за 66 turns: каждый вдвое дороже медианы и выше порога;
- по записи сессии work-backend каждой половине достался слой больше 50 файлов. Это число не пересчитано: prompt задаёт срез pathspec в `git diff`, а не списком файлов.

Одна точка ($2.5 при срезе порядка 50 файлов) задаёт направление, но не число — поэтому 20 и остаётся непроверенным.

Trigger наступил: `/review2-full deep branch vs main` на work-backend, 2026-12-23, 73 source-файла. Код ушёл группами по 20, 20, 20 и 14 файлов, всего 45 finder и extractor, затем 13 checker и 7 skeptic. Токены по transcript сессии `f06c386d`, сумма по роли; в список цен §Cost не переведены:

| Роль | Агентов | Cache read, млн | Cache write, млн | Output, тыс. |
|---|---|---|---|---|
| blast-radius | 4 | 22,7 | 0,89 | 138 |
| bug-hunter | 4 | 17,0 | 0,91 | 153 |
| contracts | 4 | 15,4 | 0,85 | 136 |
| security | 4 | 12,9 | 0,83 | 125 |
| architecture | 4 | 8,1 | 0,68 | 91 |
| test-coverage | 4 | 7,6 | 0,73 | 85 |
| comment-hygiene | 5 | 7,0 | 0,78 | 129 |
| silent-failure | 4 | 5,2 | 0,65 | 73 |
| test-quality | 3 | 4,9 | 0,53 | 64 |
| concurrency | 4 | 3,6 | 0,55 | 81 |
| performance | 4 | 2,2 | 0,40 | 33 |
| Весь прогон с checker и skeptic | 66 | 118,1 | 10,8 | 1 361 |

При одном размере группы роли расходятся по cache read в десять раз, поэтому одной границы на все роли может не хватить. Performance не дал ни одной находки, а об окне при смене пароля в кабинете независимо сообщили шесть finder.

## Action

На первом живом `deep` сопоставить стоимость каждого finder с размером его группы. Группа из 20 файлов выше порога $2.09 → уменьшить поле `shard` у finder-ролей в `skills/review2/scripts/roles.json`; заметно ниже медианы → граница может расти. Результат — замер с датой в `docs/subagent-routing.md` §Measurements, файл долга удаляется.

## Trigger

Следующий `deep` на diff больше 20 source-файлов.
