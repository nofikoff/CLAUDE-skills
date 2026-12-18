# Product baseline contract

Единственный источник правил хранения, формы профиля и плана, грамматики файлов базы знаний, владельцев, границы, свежести, вывода скриптов и языка для всех режимов `/product-baseline`. Файл режима ссылается на раздел этого документа и не пересказывает его.

## Layout

Корень — корень git-репозитория продукта, вне git — текущий каталог. У продукта, разделённого на frontend и backend репо, профиль и план лежат в backend-репо: знание о продукте живёт там и переживает переписывание клиентов (`~/.claude/CLAUDE.md` §Documentation). Клиентские репо ссылаются на них и копии не держат.

Решения, в git:

```text
docs/product-baseline/profile.md
docs/product-baseline/plan.md
```

Сырые материалы, вне git (`docs/_local/` исключён из git проекта):

```text
docs/_local/research_notes/YYYY-MM-DD-product-baseline/<topic>.md
```

- `<topic>` — `feedback-support`, `legal`, `ops` или `canon`.
- Дата в имени — локальная дата машины автора в момент начала работы.

## Profile

Профиль — ответы на вопросы [checklist.md §Profile questions](checklist.md#profile-questions), по строке на флаг:

```markdown
# Product baseline profile

**Date:** 2026-12-06

| flag | answer | note |
|---|---|---|
| eu | yes | |
| micro | unknown | автор уточнит у бухгалтера |
```

- `answer` — `yes`, `no` или `unknown`. `unknown` — законный ответ, а не нарушение: зависящие от него пункты остаются в плане с примечанием «условие не выяснено: <флаги>».
- Условие `applies` пункта: `all` либо дизъюнкция конъюнкций — `+` (и), `, ` (или), `!` (не). Вычисление трёхзначное: отрицание `unknown` — `unknown`; конъюнкция ложна при одном ложном терме, иначе при одном `unknown` — `unknown`; дизъюнкция двойственна.

План собирает `scripts/kickoff_plan.py`, а пишет модель через Write:

```markdown
# Product baseline plan

**Profile:** [profile.md](profile.md) · 2026-12-06
**Checklist:** ~/.claude/skills/product-baseline/references/checklist.md

## foundation

| id | check | owner | status | note |
|---|---|---|---|---|
| feedback.1 | Пункт «Сообщить о проблеме» на каждом экране | client | planned | |
```

- Разделы — стадии `foundation`, `launch`, `growth` ([checklist.md §Stages](checklist.md#stages)); раздел без строк не печатается; строки — в порядке checklist.
- `status` — `planned`, `done` или `n/a`. У `n/a` обязательна причина в `note`.
- Повторный kickoff сохраняет статусы и владельцев существующих строк и не удаляет строк. Ставший применимым пункт добавляется как `planned`. Строка `planned`, чей пункт перестал применяться, получает `n/a` с причиной «не применимо по профилю YYYY-MM-DD». Строка `done` или `n/a` в том же случае сохраняет статус и получает ту же причину в `note`.
- Пункт, ссылающийся на устаревший факт, получает в `note` «факт устарел: <файл>:<id>, checked <дата>»; примечания соединяются через `; `.
- id пункта не переиспользуется и не перенумеровывается: выведенный пункт остаётся в checklist со стадией `retired`, и строка плана с его id не удаляется — status называет её отдельно.

## Knowledge files

Таблицы — markdown вне code fence; `\|` внутри ячейки — литерал; обратные кавычки вокруг всей ячейки снимаются. Грамматику каждого файла держат тесты скилла.

### checklist.md

```markdown
## Profile questions

| flag | question | yes means |
|---|---|---|
| eu | Есть ли пользователи в ЕС или ЕЭЗ? | продукт доступен жителям ЕС/ЕЭЗ и не блокирует их |

## Items

### feedback

| id | check | applies | stage | severity | owner | how | sources |
|---|---|---|---|---|---|---|---|
| feedback.1 | Пункт «Сообщить о проблеме» есть на каждом экране — в меню или footer | all | foundation | high — … | client | page | APPLE-GL, DSA |
```

Блоки идут `### <block>`, по таблице на блок, в порядке файла. Разделы `## Severity scale`, `## Owners` и `## How` описывают значения колонок.

| Поле | Правило |
|---|---|
| `flag` | `[a-z]+(-[a-z]+)*`, уникален; `yes means` говорит, что значит «да», чтобы ответ был однозначным |
| `id` | `<block>.<n>`, `n` подряд с 1 внутри блока; не переиспользуется |
| `check` | что проверить; у `retired` — причина вывода; правовой пункт (`owner` = `author`, источник — закон или регулятор) несёт юрисдикцию |
| `applies` | грамматика из §Profile; каждый флаг есть в §Profile questions |
| `stage` | `foundation` · `launch` · `growth` · `retired` |
| `severity` | `high` · `medium` · `low`, затем ` — ` и обоснование |
| `owner` | значение из §Owners |
| `how` | через `, `: `code`, `config`, `page`, `dashboard`, `owner` |
| `sources` | через `, `: id из `sources.md` и ссылки на факты (§Freshness); хотя бы один id источника |

### law.md, vendors.md, benchmarks.md

| Файл | Колонки |
|---|---|
| `law.md` | `id`, `requirement`, `jurisdiction`, `applies`, `in force`, `sources`, `checked`, `recheck_after` |
| `vendors.md` | `id`, `vendor`, `what`, `free tier`, `sources`, `checked`, `recheck_after` |
| `benchmarks.md` | `id`, `figure`, `sample`, `published`, `sources`, `checked`, `recheck_after` |

- `id` уникален в файле; `sources` — id из `sources.md`; `checked` не позже сегодняшней даты; `recheck_after` — по §Freshness.
- `in force` — дата вступления в силу или `proposed`; `applies` — грамматика §Profile.
- Ссылка `law:<id>`, `vendors:<id>` или `benchmarks:<id>` на несуществующий факт — ошибка грамматики.

### sources.md

```markdown
## Sources

| id | author | title | published | url | read |
|---|---|---|---|---|---|

## Gaps

- <что не подтверждено первоисточником, с причиной и адресом>
```

- `id` — `[A-Z0-9]+(-[A-Z0-9]+)*`, уникален; `published` — дата, `—` или `≈`; `read` — дата чтения.
- Каждый id, на который ссылаются checklist и файлы фактов, есть в реестре, и каждый источник реестра процитирован хотя бы одним пунктом или фактом: источник без ссылок — мёртвая строка, тест падает на ней.

## Owners

| `owner` | Кто исполняет |
|---|---|
| `backend` | серверная часть продукта |
| `client` | веб-клиент или мобильное приложение |
| `ops` | инфраструктура, домен, провайдеры, мониторинг |
| `author` | решение автора: право, политика, деньги, выбор поставщика |
| `/mobile-app store android`, `/mobile-app store ios` | пункт, исполнение которого — в карточке магазина: зона `/mobile-app` |
| `/landing audit <page>` | пункт, исполнение которого — на посадочной странице: зона `/landing` |

Автор правит владельца в плане; повторный kickoff его правку сохраняет.

## Boundary

| Что | Чей скилл |
|---|---|
| обязательства продукта помимо основной функции: обратная связь, поддержка, данные пользователя, право, письма, оплата, эксплуатация, админка поддержки — на всех платформах; адрес поддержки и форма обращения внутри продукта | `/product-baseline` |
| нативный экран удаления аккаунта, правила магазина о нём, запрос оценки, ответы на отзывы, адрес поддержки в карточке магазина | `/mobile-app` — `/mobile-app audit <screen\|flow>`, `/mobile-app store <android\|ios>` |
| каналы связи и формы на посадочной странице бизнеса: телефон, мессенджеры, запись | `/landing` — `/landing audit <page>` |

- Запрос из зоны соседа получает команду соседа, а не исполнение: `SKILL.md` называет её и останавливается.
- Кроссплатформенные следствия удаления аккаунта — web-путь удаления, экспорт данных, срок ответа на запрос — здесь, нативный экран — у `/mobile-app`.
- Запрос задевает обе зоны («обе зоны») — называются команды обоих скиллов.
- План собирается только из checklist этого скилла. Пункты соседей в него не входят; при `mobile` или `landing` = `yes` kickoff в конце один раз называет `/mobile-app` и `/landing audit <page>`.

## Freshness

Факт с датой, сроком, ценой или отраслевой статистикой лежит в файле фактов и несёт две даты: `checked` — когда первоисточник прочитан, `recheck_after` — когда факт перестаёт выдаваться без перепроверки. Основание — `~/.claude/rules/epistemic.md`: сроки, тарифы и законы меняются после чтения.

| Файл | `recheck_after` не позже |
|---|---|
| [law.md](law.md) — действующее или предложенное правовое требование | `checked` + 6 месяцев; собственная дата требования, если она раньше |
| [vendors.md](vendors.md) — инструмент, тариф, поставщик | `checked` + 3 месяца |
| [benchmarks.md](benchmarks.md) — отраслевая цифра | `checked` + 12 месяцев |

- Месяц прибавляется календарно; несуществующий день становится последним днём месяца.
- Пункт checklist дат не несёт: пункт, который держится на датированном факте, ссылается на факт в колонке `sources` как `law:<id>`, `vendors:<id>` или `benchmarks:<id>`.
- Факт с `recheck_after` раньше сегодняшней даты — устаревший. Его печатает `scripts/freshness.py` и блок статуса. Ни режим, ни ответ на вопрос не выдаёт его как действующий: факт перепроверяется по первоисточнику или выдаётся с пометкой `FROM TRAINING (may be outdated)` и датой `checked`.
- Перепроверенный факт получает новые `checked` и `recheck_after`. Изменившийся факт меняет строку, а не добавляет вторую.

## Script output

Все три скрипта — stdlib, системный Python 3.9, только чтение. Коды выхода: `0` — вывод напечатан, нарушения включены; `2` — ошибка вызова. Вывод по-русски.

### freshness.py

```text
freshness.py [--refs DIR] [--today YYYY-MM-DD]
```

Сканирует каждую таблицу `law.md`, `vendors.md`, `benchmarks.md`:

```text
Устаревшие факты (recheck_after раньше 2027-07-01): 2
  law.md eu-withdrawal-button  recheck_after 2027-06-06, checked 2026-12-06
  vendors.md sentry-free  recheck_after 2027-03-06, checked 2026-12-06
Нарушения формата (1):
  vendors.md:14 — recheck_after позже checked + 3 мес.
```

Без устаревших — `Устаревших фактов нет на YYYY-MM-DD.` Блок нарушений печатается, только если они есть. Файла нет → нарушение `файла нет`.

### kickoff_plan.py

```text
kickoff_plan.py --profile FILE [--plan FILE] [--refs DIR] [--today YYYY-MM-DD]
```

Отбирает пункты checklist (`stage` ≠ `retired`, `applies` ≠ ложь), помечает пункты на устаревшем факте через `freshness.scan` и печатает план в форме §Profile. С `--plan` сливает с существующим планом по правилам §Profile. Неизвестный флаг в профиле или флаг checklist без ответа в профиле → в stderr строка `профиль: <проблема>`, план всё равно печатается с этими флагами как `unknown`. Последний блок stdout после строки `---` — сводка для чата:

```text
---
Пунктов: 74 (foundation 18, launch 41, growth 15); условие не выяснено: 6
Соседи: /mobile-app (mobile=yes), /landing audit <page> (landing=yes)
```

### product_baseline_status.py

```text
product_baseline_status.py [--root DIR] [--refs DIR] [--today YYYY-MM-DD]
```

`--root` по умолчанию — корень git-репо текущего каталога, вне git — текущий каталог. Блоки по порядку; пустой блок не печатается, кроме первого:

```text
Профиль: docs/product-baseline/profile.md от 2026-12-06 (unknown: 2)
План: docs/product-baseline/plan.md — 74 пункта
  foundation: planned 12, done 6
  launch: planned 41
  growth: planned 14, n/a 1
Нарушения (3):
  plan.md:21 — id feedback.9 нет в checklist
  plan.md:30 — owner «frontend» не из backend, client, ops, author, /mobile-app …, /landing …
  plan.md:44 — n/a без причины
Открытые вопросы профиля (1):
  profile.md:12 — children
Выведенные пункты в плане (1):
  plan.md:17 — email.4 выведен: <причина из checklist>
Отдано соседям: /mobile-app 2, /landing 1
Устаревшие факты базы знаний: 2 — python3 ~/.claude/skills/product-baseline/scripts/freshness.py
Дальше: /product-baseline audit — после его пакета; сейчас план ведётся вручную
```

- Без профиля первый блок — `Профиля нет в docs/product-baseline/. У продукта, разделённого на репо, профиль живёт в backend-репо.`, следующая команда — `/product-baseline kickoff`.
- Профиль есть, плана нет → `/product-baseline kickoff`.
- Нарушения есть → следующая команда — `исправь нарушения в plan.md / profile.md`.

## Language

- Профиль и план: заголовки и имена колонок — английские, текст — русский.
- Заметки исследования: тело русское, заголовки английские, цитаты — на языке оригинала.
- Всё, что `/product-baseline` говорит автору, — по-русски. Правовые пункты выводятся с юрисдикцией и пометкой «не юридическая консультация».
