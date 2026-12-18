# /seo article — review leftovers and live-run gaps

## Open

### A. Phone rule: a dotted number passes, a date followed by a number is a false finding
- **Next actor:** us
- **Closes when:** event: точечный номер — находка, дата с пятизначным числом — нет — `cd skills/seo/scripts && /usr/bin/python3 -B -c "import brief_file as b; raise SystemExit(0 if b.personal_findings('+380 44.123.45.67') and not b.personal_findings('04.11.2026 10000 сервисов') else 1)"`
- **Affects:** skills/seo/scripts/brief_file.py · skills/seo/references/contract.md
- **Filed:** 2026-11-09
- **Source:** пакет 013 T053, T055, T057, retired `0ad7ff5`; /review2 2026-11-04 (отчёт в docs/_local/scratch/)
- **Postponed until:** 2026-12-29 — вне области пакета 022 (публикация репозитория), логику не меняет (revision 2026-12-15)

#### Context
`IPV4` в `_split_number` вырезает хвост `44.123.45.67` до чтения цепочки, а `audit_measures.PHONE` читает число после даты. Решение автора по T053: закрыть ценой находки на `порт 80 192.168.1.1`. Цепочка `2014/512/CFSP, …` тоже даёт ложную находку (живой прогон 013, S6). `contract.md:59` не называет маску `seo_status.py`, строка телефона в §Brief file (`contract.md:256`) — исключения даты `DD.MM.YYYY` и IPv4.

### B. A multi-word deny.txt entry is missed when the spaces differ
- **Next actor:** us
- **Closes when:** event: запись с неразрывным пробелом находится — `cd skills/seo/scripts && /usr/bin/python3 -B -c "import brief_file as b; raise SystemExit(0 if b.deny_findings('Иван Иванов', ['Иван Иванов'], 'x') else 1)"`
- **Affects:** skills/seo/scripts/brief_file.py
- **Filed:** 2026-11-09
- **Source:** пакет 013 T054, retired `0ad7ff5`
- **Postponed until:** 2026-12-29 — вне области пакета 022 (публикация репозитория), логику не меняет (revision 2026-12-15)

#### Context
U+00A0, U+202F, два пробела, перенос строки и `&nbsp;` между словами рвут совпадение, U+00AD и U+200B внутри слова — тоже. Решение автора: `fold`, `deny_findings` и `mask_deny` сворачивают пробелы, невидимые символы и HTML-сущности одинаково.

### C. The seo CLI started from a deleted directory dies with a traceback
- **Next actor:** us
- **Closes when:** event: запуск из удалённого cwd выходит с кодом 2 — `(r=$PWD; d=$(mktemp -d) && cd "$d" && rmdir "$d" && /usr/bin/python3 -B "$r/skills/seo/scripts/seo_article.py" next x 2>/dev/null; test $? -eq 2)`
- **Affects:** skills/seo/scripts/seo_status.py · skills/seo/scripts/seo_article.py
- **Filed:** 2026-11-09
- **Source:** пакет 013 T056, retired `0ad7ff5`
- **Postponed until:** 2026-12-29 — вне области пакета 022 (публикация репозитория), логику не меняет (revision 2026-12-15)

#### Context
`find_root` вызывается до `run_masked`, поэтому `os.getcwd()` бросает `FileNotFoundError` мимо маски: выход 1 и traceback вместо одной строки и кода 2. Так устроены и `seo_status.py`, и `seo_article.py`.

### D. The SERP collector code passes through the model as text
- **Next actor:** us
- **Closes when:** event: collect-code пишет файл для `filename` — `grep -q -- '--out' skills/seo/scripts/seo_core.py`
- **Affects:** skills/seo/scripts/seo_core.py · skills/seo/references/modes/article.md · skills/seo/references/modes/core.md
- **Filed:** 2026-11-09
- **Source:** пакет 013 T058, retired `0ad7ff5`
- **Postponed until:** 2026-12-29 — вне области пакета 022 (публикация репозитория), логику не меняет (revision 2026-12-15)

#### Context
Параметр `filename` у Playwright MCP читает файлы только из корня проекта и `.playwright-mcp/`, поэтому 5 KB кода проходят через модель при каждой загрузке выдачи, хотя процедура запрещает этот код править. Нужен `collect-code --out <project>/.playwright-mcp/<name>.js`, а процедуре — передавать `filename`.

### E. Address and links of pages that do not exist yet
- **Next actor:** us
- **Closes when:** decision: автор — следующая статья nx-p под префиксом без маршрута проходит шаг адреса без ручной правки core.csv и без ссылки на 404
- **Affects:** skills/seo/scripts/brief_file.py · skills/seo/scripts/draft_file.py · skills/seo/scripts/seo_map.py · skills/seo/references/modes/article.md
- **Filed:** 2026-11-09
- **Source:** пакет 013 T059–T061, retired `0ad7ff5`
- **Postponed until:** 2026-12-29 — вне области пакета 022 (публикация репозитория), логику не меняет (revision 2026-12-15)

#### Context
Связь на страницу со статусом `planned` обязательна для черновика, и ни одна проверка не смотрит статус цели: опубликованная статья вела бы на 404. Смена `url` в карте не трогает `target_url` в `core.csv`, а `seo_map.py check` это расхождение не видит. Шаг 3 сверяет с маршрутами проекта одну страницу, а не все страницы под `kb_prefix` без маршрута; вопрос об адресе повторился на skorost-interneta 2026-11-06.

### F. Interview and Claims: counter, address against answers, experience schema, source identity
- **Next actor:** us
- **Closes when:** decision: автор — по следующему живому прогону /seo article
- **Affects:** skills/seo/scripts/seo_article.py · skills/seo/scripts/brief_file.py · skills/seo/references/modes/article.md
- **Filed:** 2026-11-09
- **Source:** пакет 013 T062–T065, retired `0ad7ff5`
- **Postponed until:** 2026-12-29 — вне области пакета 022 (публикация репозитория), логику не меняет (revision 2026-12-15)

#### Context
`next` считает строки интервью, а печатает «блоков». `url` фиксируется до интервью и с ответами не сверяется: адрес обещал LG, а автор настраивал Samsung и Sony. Вопросы шага 7 не выводятся из `firsthand[]` проекта, а дата точнее ответа автора выдумывается. Источник опознаётся по названию, а не по разработчику или домену: два «OTT Player» разных разработчиков.

### G. scan gives false findings on the bibliography, an App Store id and a binary diff
- **Next actor:** us
- **Closes when:** decision: автор — по следующему commit статьи с источником Google Play или со снимками
- **Affects:** skills/seo/scripts/seo_article.py · skills/seo/scripts/brief_file.py
- **Filed:** 2026-11-09
- **Source:** пакет 013 T066, T071, retired `0ad7ff5`
- **Postponed until:** 2026-12-29 — вне области пакета 022 (публикация репозитория), логику не меняет (revision 2026-12-15)

#### Context
Query-строку у пункта библиографии в staged diff `scan` не узнаёт: исключение «часть адреса» он знает только для строк `Claims`. `id` и 10 цифр отдельным токеном читается как телефон. С `git diff --cached --text` байты PNG дали 200 находок. Команда шага 12 уже без `--text` (`article.md:44`), поэтому осталось научить `scan` пропускать бинарные блоки.

### H. Brief vocabulary: a screenshot of a source and a check by browser
- **Next actor:** us
- **Closes when:** event: в VIA есть browser и видов картинок больше трёх — `cd skills/seo/scripts && /usr/bin/python3 -B -c "import brief_file as b; raise SystemExit(0 if 'browser' in b.VIA and len(b.IMAGE_KINDS) > 3 else 1)"`
- **Affects:** skills/seo/scripts/brief_file.py · skills/seo/references/contract.md · skills/seo/references/article-form.md · skills/seo/references/modes/article.md
- **Filed:** 2026-11-09
- **Source:** пакет 013 T068, T069, retired `0ad7ff5`
- **Postponed until:** 2026-12-29 — вне области пакета 022 (публикация репозитория), логику не меняет (revision 2026-12-15)

#### Context
Снимки сайта-источника записаны как `evidence` с `manual`, и честность держится только на подписи. Страницы за Cloudflare и страницы, которые собирает JS, честно проверяются только браузером, а `via` такого значения не знает.

### I. Editing an article after the transfer
- **Next actor:** us
- **Closes when:** decision: автор — по следующей правке уже перенесённой статьи
- **Affects:** skills/seo/scripts/seo_article.py · skills/seo/references/modes/article.md
- **Filed:** 2026-11-09
- **Source:** пакет 013 T070, T072, retired `0ad7ff5`
- **Postponed until:** 2026-12-29 — вне области пакета 022 (публикация репозитория), логику не меняет (revision 2026-12-15)

#### Context
`check-draft --against` находит проверяемый файл как «вторую копию текста», а шага правки после commit 2 в процедуре нет. Снимки 375 и 1280 px делаются после переноса, поэтому дефект вёрстки уходит третьим commit (skorost-interneta `a79c305`).

### J. Article numbers against a published /landing block
- **Next actor:** us
- **Closes when:** decision: автор — по следующей статье, чьи числа пересекаются с блоком посадочной страницы
- **Affects:** skills/seo/references/modes/article.md
- **Filed:** 2026-11-09
- **Source:** пакет 013 T073, retired `0ad7ff5`
- **Postponed until:** 2026-12-29 — вне области пакета 022 (публикация репозитория), логику не меняет (revision 2026-12-15)

#### Context
FAQ главной nx-p давал скорости без источника, а статья по справкам Netflix и YouTube — другие. Шагу 10 нужна сверка чисел черновика с текстом страниц проекта и при расхождении — указание автору на `/landing draft <page> <block>`.

## Closed
