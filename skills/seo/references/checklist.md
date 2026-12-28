# Checklist

Единственный источник правил аудита `/seo audit`: режим оценивает сайт только по строкам `## Rules` и своих правил не добавляет. Источники правил — [`sources.md`](sources.md); форма файла находок — [`contract.md` §Audit file](contract.md#audit-file). Проверка этого файла и реестра — `python3 ~/.claude/skills/seo/scripts/seo_audit.py check-catalog`.

Новая идея или исследование проходит три шага: заметка в [`research/`](research/) с вердиктом по каждому утверждению, строки `sources.md` для прочитанных источников, строка здесь. Заметка несёт разделы `## Provenance` и `## Claims` (`claim | class | checked | verdict`); вердикт — `accepted → <id правила или раздел, куда утверждение легло>`, `rejected: <причина>` или `pending: <нужный замер>`. Правило, для которого уже есть функция замера, входит без пакета Spec Kit. Новое измерение — новая функция в `scripts/audit_measures.py` — это пакет.

## Evidence classes

Класс правила — класс самого сильного источника, который поддерживает его утверждение, по порядку A > B > C > D. Важность находки — `min(impact, потолок класса)`, и модель её не меняет.

| class | what it is | ceiling |
|---|---|---|
| A | документация поисковой системы: Google Search Central, справка Search Console, web.dev | без ограничения |
| B | контролируемый эксперимент: есть контрольная группа страниц | без ограничения |
| C | кейс одного сайта «до/после» без контроля | `medium` |
| D | мнение практика: пост, доклад, переписка | `low`, «гипотеза» |
| E | гипотеза скилла, поддерживающего источника нет | `low`, «гипотеза» |

Источник, который правилу противоречит, пишется в `sources` с префиксом `!`. Противоречие источника класса A опускает потолок до `low`; из двух потолков действует меньший. Правило класса C, D или E несёт `remeasure` — что смотреть в Search Console и через сколько недель после `applied`.

`threshold` — имя константы `scripts/audit_measures.py`, `Anchor stop-list` или `—`: значение живёт в скрипте, а почему оно такое — в [`## Thresholds`](#thresholds).

## Rules

| id | group | check | measure | threshold | impact | evidence | sources | action | remeasure |
|---|---|---|---|---|---|---|---|---|---|
| internal-links.1 | internal-links | внутренняя ссылка ведёт на адрес с ответом 4xx | broken_links | — | high | A | GSC-INDEXING | заменить адрес ссылки рабочим или убрать ссылку | |
| internal-links.2 | internal-links | внутренняя ссылка ведёт на свой адрес с редиректом 3xx | redirect_links | — | low | A | GOOGLE-MOVE, SP-REDIRECT | заменить адрес ссылки конечным адресом цепочки редиректов | |
| internal-links.3 | internal-links | страница с ответом 200, кроме главной каждого хоста сайта, без входящих ссылок с других страниц; ребро редиректа считается входящим | orphans | — | high | A | GOOGLE-LINKS | поставить на страницу ссылку со страницы её темы; без показов в Search Console — решить, удалить страницу или связать | |
| internal-links.4 | internal-links | анкор из стоп-листа языка страницы | generic_anchors | Anchor stop-list | medium | A | GOOGLE-LINKS | заменить анкор описательным — запросом кластера целевой страницы из `core.csv` | |
| internal-links.5 | internal-links | один анкор на одном языке ведёт на два адреса или больше | anchor_conflicts | — | low | D | BOBBINK-ADVICE | развести анкоры: у каждого адреса свой, из запросов его кластера | gsc: клики целевых страниц анкора, 8 недель после applied |
| internal-links.6 | internal-links | страница на позициях 8–15 с показами не ниже порога без ссылок со страниц своего кластера | striking | STRIKING_MIN_IMPRESSIONS | high | C | BOBBINK-CASE | ссылка из текста страницы-донора на цель с анкором из запросов кластера цели | gsc: позиция и клики страницы, 6 недель после applied |
| internal-links.7 | internal-links | на странице больше порога уникальных внутренних адресов | link_count | LINKS_PER_PAGE_MAX | low | D | BOBBINK-ADVICE | сократить шаблонные ссылки — меню, footer, блоки «похожее» — до страниц, которые важны | gsc: показы страниц, ссылки на которые убраны, 8 недель после applied |
| link-preview.1 | link-preview | страница с ответом 200 без og:image | preview_missing | — | high | A | GOOGLE-DISCOVER, GOOGLE-IMAGES | объявить на странице og:image — картинку страницы или общую картинку сайта, без логотипа и текста | |
| link-preview.2 | link-preview | og:image на хосте сайта не отвечает 200 с типом image/* | preview_broken | — | high | A | GOOGLE-DISCOVER | положить картинку по адресу из og:image или исправить адрес | |
| link-preview.3 | link-preview | og:image на хосте сайта уже порога | preview_narrow | PREVIEW_MIN_WIDTH | medium | A | GOOGLE-DISCOVER | заменить картинку превью картинкой шириной от порога | |

## Anchor stop-list

Анкор совпадает со строкой после trim, схлопывания пробелов и приведения к нижнему регистру. `skill` в `source` — выбор скилла: перевод и расширение примеров Google.

| lang | anchor | source |
|---|---|---|
| en | click here | GOOGLE-LINKS |
| en | read more | GOOGLE-LINKS |
| en | here | skill |
| en | more | skill |
| en | learn more | skill |
| en | details | skill |
| ru | нажмите здесь | skill |
| ru | читать далее | skill |
| ru | подробнее | skill |
| ru | здесь | skill |
| ru | тут | skill |
| ru | далее | skill |
| ru | узнать больше | skill |
| uk | натисніть тут | skill |
| uk | тисніть тут | skill |
| uk | читати далі | skill |
| uk | детальніше | skill |
| uk | докладніше | skill |
| uk | тут | skill |
| uk | далі | skill |
| uk | дізнатися більше | skill |

## Thresholds

Основание каждого порога аудита. Значение здесь не повторяется: оно живёт в константе `scripts/audit_measures.py`, а `AUDIT_MAX_AGE_DAYS` — в `scripts/seo_status.py`. Срок `remeasure` — текст колонки правила, константы у него нет.

| constant | basis |
|---|---|
| `CRAWL_MAX_AGE_DAYS` | выбор скилла: аудит судит живой сайт, а снимок старше вчерашнего пропускает правки, ради проверки которых его перезапускают |
| `GSC_MAX_AGE_DAYS` | выбор скилла: окно снимка — 90 дней с лагом 3 дня (`gsc_fetch.py`), неделя меняет в нём мало |
| `STRIKING_POSITION` | `BOBBINK-ADVICE` |
| `STRIKING_MIN_IMPRESSIONS` | выбор скилла: порядка одного показа в день за окно снимка; ниже позиция страницы — шум выборки |
| `STRIKING_MAX_DONORS` | выбор скилла, в `BOBBINK-CASE` числа нет; порог режет только список доноров в находке, который идёт по убыванию показов, и на отбор страниц не влияет |
| `LINKS_PER_PAGE_MAX` | выбор скилла; опубликованной нормы Google на 2026-10-16 не нашлось |
| `PREVIEW_MIN_WIDTH` | `GOOGLE-DISCOVER`: «At least 1200 px wide» |
| `PAGERANK_NOTABLE` | выбор скилла |
| `PAGERANK_DAMPING` | Brin и Page (1998), из памяти модели, не проверено; на сравнение «до/после» влияет мало |
| `AUDIT_MAX_AGE_DAYS` | выбор скилла, как `POSITIONS_MAX_AGE_DAYS` статуса |
