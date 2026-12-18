# Content Structure and Markup: Lists, Tables, Comparisons

Разбор советов о разметке статьи — списки, таблицы, сравнения, заголовки, — собранный по просьбе автора 2026-11-03. Принятое легло в форму статьи [`../article-form.md`](../article-form.md); источники — [`../sources.md`](../sources.md).

## Provenance

- Повод — страница о санкциях проекта nx-p.com (ветка `feat/sanctions-article`, коммит `bb6733c`). На ней хронология и каналы стали HTML-таблицами с `<caption>` и `<th scope="col">`, а 21 первоисточник — списком `<ol>`: таблица из четырёх колонок занимала 621 px при ширине экрана 375 px.
- Документация поисковых систем прочитана 2026-11-03: `GOOGLE-SNIPPETS`, `GOOGLE-STARTER`, `GOOGLE-AI-FEATURES`, `GOOGLE-AI-OPT`, `GOOGLE-AI-BLOG`, `GOOGLE-HELPFUL`, `WEBDEV-TABLES`, `WEBDEV-LISTS`.
- Практики прочитаны 2026-11-03: Ahrefs (`AHREFS-SNIPPETS`), iPullRank (`KING-CHUNKING`), AirOps (`AIROPS-CITATIONS`). Контролируемых экспериментов, то есть класса B, о форме блоков статьи поиск не нашёл. У SearchPilot опубликованного теста таблиц или списков нет.
- Справка Яндекс Вебмастера «Быстрый ответ» (`yandex.ru/support/webmaster/ru/search-appearance/fast`) не ответила 2026-11-03 ни на WebFetch, ни на curl. Её содержание известно только из пересказа, поэтому в реестр она не внесена.
- Цитату John Mueller «we can recognize tables on a page» приводят только вторичные статьи; первоисточник поиск 2026-11-03 не нашёл.

## Claims

| claim | class | checked | verdict |
|---|---|---|---|
| Разметкой — schema.org, `<thead>`, особыми тегами — можно добиться блока ответа Google (featured snippet) | — | `GOOGLE-SNIPPETS`: «You can't. Google systems determine whether a page would make a good featured snippet»; совет «размечайте thead ради сниппета» есть только у SEO-блогов (ranked.ai, seo-day.de) | rejected: Google это прямо отрицает |
| Для AI Overviews и AI Mode нужны особая разметка, файлы для ИИ, `llms.txt`, особый schema.org | — | `GOOGLE-AI-FEATURES`: «There are no additional requirements to appear in AI Overviews or AI Mode»; «There's also no special schema.org structured data that you need to add»; `GOOGLE-AI-OPT`: «You don't need to create new machine readable files, AI text files, markup, or Markdown» | rejected |
| Текст надо дробить на мелкие куски, чтобы ИИ его понял (chunking) | D | против — A, `GOOGLE-AI-OPT`: «There's no requirement to break your content into tiny pieces for AI to better understand it.»; за — `KING-CHUNKING`: абзац о двух темах, разделённый на два, поднял косинусную близость к запросу «machine learning» с 0,541 до 0,645. Измерена близость векторов, а не позиции и не цитирование; абзац один, модель не названа | rejected: дробление ради ИИ |
| Один раздел — одна тема, над разделом — заголовок | A | `GOOGLE-AI-OPT`: «People generally appreciate it when web pages are organized by paragraphs and sections, along with headings that provide a clear structure to navigate content.»; `GOOGLE-STARTER`: «Break up long content into paragraphs and sections, and provide headings»; `KING-CHUNKING` (D) согласен | accepted → форма, §Sections и §Blocks |
| Порядок и число заголовков влияют на ранжирование | — | `GOOGLE-STARTER`: «from Google Search perspective, it doesn't matter if you're using them out of order»; «There's also no magical, ideal amount of headings» | rejected как фактор ранжирования; порядок уровней без пропусков сохранён ради программ чтения с экрана — тот же источник: «fantastic for screen readers» |
| Семантический HTML — фактор ранжирования | — | `GOOGLE-STARTER`: «The web in general is not valid HTML, so Google Search can rarely depend on semantic meanings»; `GOOGLE-AI-OPT`: «focus on human readability and don't worry about perfect code» | rejected как фактор; семантика остаётся ради читателя и программ чтения с экрана |
| Данные, которые сравнивают, сортируют или сопоставляют, — `<table>`, и только данные | A | `WEBDEV-TABLES`: «If data is being presented, compared, sorted, calculated, or cross-referenced, then `<table>` is probably the right choice»; «Only use a table for data» | accepted → форма, §Blocks |
| У таблицы есть `<caption>` — первым дочерним элементом `<table>`, у заголовков — `<th>` | A | `WEBDEV-TABLES`: «The `<caption>` element should be the first element nested in the `<table>` element»; `<th>` несёт роли columnheader и rowheader | accepted → форма, §Blocks; таблица Markdown не даёт ни `<caption>`, ни `scope`, поэтому таблица статьи пишется HTML-блоком |
| `<ol>` — порядок имеет смысл, `<ul>` — не имеет, `<dl>` — пары «термин — описание» | A | `WEBDEV-LISTS` | accepted → форма, §Blocks |
| Таблицу из `<div>` и CSS Google распознаёт хуже, чем `<table>` | — | пересказ слов Mueller во вторичных статьях, первоисточник не найден 2026-11-03 | pending: первоисточник не найден; правило «данные — `<table>`» держится на `WEBDEV-TABLES` |
| Блок ответа на вопрос повторяет формат, который выдача показывает по этому вопросу: абзац, список или таблица | D | `AHREFS-SNIPPETS` (2017): «Match your content to the current format of the snippet»; это совет автора, данными исследования он не измерен | accepted → форма, §Blocks, как выбор формы по снимку выдачи, без ожидания эффекта |
| Страницы сравнения с таблицами и страницы со списками ChatGPT цитирует чаще | D | `AIROPS-CITATIONS`: «Pages with 3 tables earn 25.7% more citations», «Comparison pages showed the strongest lift»; 217 508 страниц, только ChatGPT, корреляция, контроля нет | accepted → форма, §Blocks: сравнение оформляется таблицей; rejected как целевое число таблиц или списков — количество блоков задаёт содержание |
| Предложения в среднем до 10 слов дают +18,8% цитирований | D | `AIROPS-CITATIONS`, корреляция | rejected: длину предложения задаёт `response-style.md` §Syntax, целевое число корреляции не переносится |
| Есть оптимальная длина статьи | — | `GOOGLE-HELPFUL`: «Are you writing to a particular word count because you've heard or read that Google has a preferred word count?»; `GOOGLE-AI-OPT`: «There's no ideal page length» | rejected: длину задаёт объём информации |
| Статья даёт своё, а не пересказ, и показывает источники | A | `GOOGLE-HELPFUL`: «insightful analysis or interesting information that is beyond the obvious», «Are you mainly summarizing what others have to say without adding much value?», «clear sourcing» | accepted → форма, §Sections: «Суть» и обязательная библиография |
| Читателю очевидно, кто автор | A | `GOOGLE-HELPFUL`: «Is it self-evident to your visitors who authored your content?» | accepted: уже Hard rule 5 `SKILL.md` — подпись эксперта |
| Структурированные данные повторяют только видимое на странице | A | `GOOGLE-AI-BLOG`: «all the content in your markup is also visible on your web page» | accepted → форма, §Markup |
| Яндекс чаще берёт в быстрый ответ хорошо структурированную страницу | — | только пересказ справки (Timeweb); справка не ответила 2026-11-03 | pending: прочитать справку Яндекса и внести в реестр |

## Reading

Добавлено 2026-11-03 после замечания автора nx-p.com: семь вопросов руководства — H3 и абзац, над заголовком 16 px, под ним 12 px — «рябит в глазах». Форма статьи описывала разделы и разметку, но не то, как страница читается глазами.

| claim | class | evidence | verdict |
|---|---|---|---|
| Отступ над заголовком больше отступа под ним и больше промежутка между абзацами | D | `BUTTERICK-SPACE` | accepted → форма, §Reading |
| Вопросы с независимыми ответами — аккордеон с видимым признаком раскрытия, кликабельна вся строка | D | `NNG-ACCORDIONS` | accepted → форма, §Reading |
| Текст, который читают подряд (суть, история), в аккордеон не прячется | D | `NNG-ACCORDIONS`: «When users are likely to immerse in a continued flow of reading» | accepted → форма, §Reading |
| Свёрнутый текст индексируется наравне с видимым | — | `GOOGLE-MOBILE-FIRST` разрешает аккордеоны при равном контенте, о весе молчит | pending: в аккордеон идут только ответы, повторённые в «Сути»; ключевой текст не сворачивается |
