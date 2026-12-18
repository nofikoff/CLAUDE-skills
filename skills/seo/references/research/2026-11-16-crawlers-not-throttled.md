# Crawlers, AI Crawlers Included, Are Not Blocked or Throttled

Решение автора 2026-11-16, принятое на замере Subglish: «OpenAI GPTBot — даёт нам больше всего трафика из клиентов сегодня, предлагаю его НЕ блокировать». Проектное решение о конкретном лимите старше этой заметки ([Precedence](../contract.md#precedence)): у Subglish это ADR backend-репозитория, пересматривающий ADR-022.

## Rule

- AI-обходчики (GPTBot, OAI-SearchBot, ChatGPT-User и подобные) не закрываются в `robots.txt` и не ограничиваются общим лимитом запросов наравне с Googlebot, Bingbot и YandexBot.
- Снимать общий лимит можно только по признаку, который проверил edge: у Cloudflare это поле `cf.client.bot`, а Transform Rule сначала удаляет копию заголовка клиента, потом ставит свой. По `User-Agent` лимит не снимается никогда: его пишет любой скрейпер.
- Платный вызов, результат которого хранится вечно, роботу тоже не ограничивается. У Subglish это перевод слова моделью: автор 2026-11-16 — «то что роботы будут жрать токены наших переводов — ничего страшного, все переводы кешируются в БД и остаются навечно». Расход такого вызова ограничен размером каталога, а не числом обходов.
- Ограничение остаётся там, где каждый обход тратит заново или где бюджет общий с посетителями: общая суточная квота внешнего API (YouTube Data API), служебные фоновые бюджеты.

## Cloudflare

Решение автора 2026-11-30: на Cloudflare доступ для AI-обходчиков открыт на всех его зонах. Повод — Cloudflare по умолчанию не пропускает Perplexity.

- Выключены `Block AI bots` (`ai_bots_protection`), managed robots.txt (`is_robots_txt_managed`; он дописывает к robots.txt сайта запрет AI-обучения) и политики `ai_training` / `ai_search` / `ai_user`.
- Bot Fight Mode на Free выключен. Правилом его не обойти: «You cannot bypass or skip Bot Fight Mode using WAF custom rules or Page Rules» ([Bot Fight Mode](https://developers.cloudflare.com/bots/get-started/bot-fight-mode/), прочитано 2026-11-30).
- Правило против ботов в WAF исключает `cf.client.bot` и IP List `$ai_crawlers`. В этом списке опубликованные адреса AI-обходчиков, которых Cloudflare не верифицирует. Сейчас это Perplexity: Cloudflare снял её с verified bots ([блог Cloudflare, 2025-08-04](https://blog.cloudflare.com/perplexity-is-using-stealth-undeclared-crawlers-to-evade-website-no-crawl-directives/)), поэтому `cf.client.bot` для PerplexityBot ложен. Источники списка: [perplexitybot.json](https://www.perplexity.ai/perplexitybot.json) (краулер) и [perplexity-user.json](https://www.perplexity.ai/perplexity-user.json) (запросы пользователей), оба нужны. Исключение по `User-Agent` запрещено по той же причине, что и в §Rule.
- На Free разрешён один custom list на аккаунт, поэтому `$ai_crawlers` занимает этот слот, а IP сервера пишется прямо в выражение.
- Открытый Cloudflare ничего не даёт, если robots.txt самого сайта закрывает AI-обходчиков. Поэтому проверяется и он.

Замер, GraphQL `httpRequestsAdaptiveGroups` за 24 ч до 2026-11-30, `userAgent` содержит `Perplexity`. На gems.ua 7 запросов PerplexityBot по HTTP/1.1 получили `403`, `securityAction=block`: их отклонило правило «HTTP/1.1 без `cf.client.bot`». Ещё 9 запросов по HTTP/2 получили `200`. На novikov.ua один запрос получил `403` так же.

## Measurement

Subglish, журнал `nginx.subglish` за 2026-11-09 — 2026-11-16, лимит `api` 60 запросов в минуту на адрес:

| Отправитель (адрес из `xff`) | Запросов | Отказов 429 |
|---|---|---|
| `74.7.*` — диапазоны OpenAI GPTBot и OAI-SearchBot | 4 658 934 | 1 051 694 |
| `66.249.*` — Googlebot | 48 | 0 |
| Yandex | 22 | 0 |
| Bing | 6 | 0 |

Шесть адресов с наибольшим числом отказов входят в `openai.com/gptbot.json` (сверено 2026-11-16).

## Recognising a Crawler Behind SSR

- Запрос SSR приходит в API с `User-Agent` сервера frontend (`node`), поэтому по UA робот не виден. Его видно только по адресу посетителя, который frontend передаёт в `X-Forwarded-For`; nginx пишет его в поле `xff=`.
- Адрес сверяется с опубликованными списками: [gptbot.json](https://openai.com/gptbot.json), [searchbot.json](https://openai.com/searchbot.json), [chatgpt-user.json](https://openai.com/chatgpt-user.json) (прочитаны 2026-11-16).
- Повтор замера на production Subglish:

```bash
docker logs nginx.subglish --since 168h 2>/dev/null \
  | awk -F'"' '{split($3,a," "); if (a[1]==429) c[$8]++} END {for (k in c) print c[k], k}' \
  | sort -rn | head
```

## Open

- Входит ли GPTBot в `cf.client.bot`, на 2026-11-16 не проверено. Cloudflare ведёт категории верифицированных ботов `AI Crawler`, `AI Search` и `AI Assistant` ([Verified bot categories](https://developers.cloudflare.com/bots/concepts/bot/verified-bots/categories/), прочитано 2026-11-16), но страница не называет GPTBot и не связывает категории с `cf.client.bot`. Проверка — число отказов 429 для `74.7.*` после выкладки исключения.
