# Link Preview: og:image Is Measured by the Crawl

Каждая страница с ответом 200 объявляет `og:image`; картинка на хосте сайта отвечает 200 с типом картинки и шириной не меньше 1200 px. Основание — страница Google о Discover: картинку страницы для миниатюры выбирают по schema.org или по `og:image`. Источники — [`../sources.md`](../sources.md); правила легли в [`../checklist.md`](../checklist.md), группа `link-preview`.

## Provenance

- Повод — Subglish 2026-11-30: ни одна страница восьми языковых сайтов, кроме статей блога на `www` с их обложками, не отдавала `og:image` (локальный обход 2026-12-01: 63 страницы из 99 обойдённых), ссылка в Telegram приходила голой текстовой карточкой, и заметил это автор глазами. Страница `/in-progress` называла `/images/word-cards.jpg`, которого в проекте не было. Исправлено коммитом `6bc45d34` репозитория subglish frontend.
- Страницу Discover прочитал агент WebFetch 2026-11-30, HTTP 200, даты обновления на странице нет. Цитаты ниже дословны.
- Документация карточек X: `developer.x.com/en/docs/x-for-websites/cards/overview/markup` ответил фетчеру 402, в браузере перенаправляет на корень `docs.x.com`, в `docs.x.com/sitemap.xml` 2026-11-30 нет ни одного адреса со словом `card`.

## Claims

| claim | class | checked | verdict |
|---|---|---|---|
| `og:image` задаёт картинку страницы, которую Google берёт в миниатюру Discover | A | `GOOGLE-DISCOVER`: «Use either schema.org markup or the og:image meta tag to specify a large image that's relevant and representative of the web page, as this can influence which image is chosen as the thumbnail in Discover» | accepted → `link-preview.1` (нет `og:image`) и `link-preview.2` (картинка по адресу не грузится) |
| Картинка превью — не меньше 1200 px в ширину | A | `GOOGLE-DISCOVER`: «At least 1200 px wide»; «High resolution of more than 300,000 total pixels» | accepted → `link-preview.3`, константа `PREVIEW_MIN_WIDTH`. Число пикселей не проверяется: при ширине 1200 и любом разумном соотношении сторон порог 300 000 перекрыт |
| Логотип и картинка с текстом — плохое превью | A | `GOOGLE-IMAGES`: «Avoid using a generic image (for example, your site logo) or an image with text in the schema.org markup or og:image meta tag.» | accepted как ручная проверка правила 10 `SKILL.md`: скрипт логотип и текст не различает |
| Большая картинка в Discover требует `max-image-preview:large` | A | `GOOGLE-DISCOVER`: «Enabled by the max-image-preview:large setting, or by using AMP» | pending: вне пакета 020; правило о `robots` — отдельная задача |
| Для попадания в Discover нужны особые теги | A | `GOOGLE-DISCOVER`: «No special tags or structured data are required» | rejected: правила группы говорят о картинке превью, а не о допуске в Discover |
| `og:image` — обязательное свойство Open Graph | — | протокол Open Graph (ogp.me), не прочитан в этой сессии | rejected как основание: не документация поисковой системы, по шкале каталога дал бы класс `E` с потолком `low` |
| `twitter:card` = `summary_large_image` нужен для большой карточки X | — | страницы документации нет (см. Provenance) | rejected: правила без источника каталог не принимает; X на практике читает `og:image`, но это не проверено |
