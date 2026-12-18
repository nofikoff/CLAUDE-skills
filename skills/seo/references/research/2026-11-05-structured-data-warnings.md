# Structured Data Warnings: Product, Review, AggregateRating

Разбор предупреждений Search Console о структурированных данных и правил разметки отзывов, собранный по просьбе автора 2026-11-05. Источники — [`../sources.md`](../sources.md). Решение проекта о разметке старше этой заметки ([Precedence](../contract.md#precedence)): запрет записан в `Project constraints` его `domain.md`.

## Provenance

- Повод — письмо Search Console для nx-p.com от 2026-11-05 (`WNC-10030322`): «Product snippets structured data issues», два некритических пункта — `Missing field "review"` и `Missing field "aggregateRating"`.
- Production nx-p.com проверен запросом 2026-11-05 (`curl` главной, `germany.nx-p.com` и четырёх адресов `/obzory/` из `sitemap-0.xml`, разбор `application/ld+json`). На главной и страновых хостах стоит `Product` с `name`, `description` и `AggregateOffer` (`lowPrice`, `highPrice`, `priceCurrency`, `offerCount`), без `review` и `aggregateRating`. На страницах `/obzory/` нет ни `Product`, ни `Review`. Значит, письмо описывает `Product` блока цен.
- У nx-p.com отсутствие отзывов в разметке — решение проекта: 002:FR-124 запрещает разметку отзывов и рейтинга вне `/obzory/`, ADR-006 проекта отклонил сбор отзывов с внешним источником.
- Документация Google прочитана 2026-11-05: `GOOGLE-PRODUCT`, `GOOGLE-REVIEW-SNIPPET`, `GOOGLE-SD-POLICIES`.

## Claims

| claim | class | checked | verdict |
|---|---|---|---|
| Некритическое `Missing field "review"` или `"aggregateRating"` в отчёте Product snippets — дефект, который надо исправить | — | `GOOGLE-PRODUCT`: «Product snippets require either `review` or `aggregateRating` or `offers`»; «the product snippets section of the Rich Results Test may report a warning» … «if you provide `offers` without `review` or `aggregateRating` properties» | rejected: при `name` и `offers` страница уже соответствует требованиям, предупреждение предсказано документацией |
| Предупреждение снимается любыми отзывами или рейтингом в разметке | A | `GOOGLE-SD-POLICIES`: «Don't mark up irrelevant or misleading content, such as fake reviews»; «note that reviews or ratings not by actual users may result in manual action»; `GOOGLE-REVIEW-SNIPPET`: «Make sure the review content you mark up are readily available to users from the marked-up page.»; «Don't aggregate reviews or ratings from other websites.» | rejected: разметка отзыва допустима, только когда отзыв настоящего пользователя виден на этой же странице. Рейтинг из чужого сайта, придуманный или невидимый — основание для ручной меры |
| `AggregateRating` можно поставить без числа оценок | — | `GOOGLE-REVIEW-SNIPPET`: «At least one of `ratingCount` or `reviewCount` is required.» | rejected: средняя оценка без числа оценок не соответствует требованиям |
| Ручная мера за разметку понижает позиции | — | `GOOGLE-SD-POLICIES`: «A structured data manual action means that a page loses eligibility for appearance as a rich result;» «it doesn't affect how the page ranks in Google web search.» | rejected: страница теряет расширенный сниппет, позиции не меняются. Цена нарушения — сниппет, а не трафик целиком |
| Отзывы о себе на своём сайте запрещены для любого типа | A | `GOOGLE-REVIEW-SNIPPET`: «If the entity that's being reviewed controls the reviews about itself, their pages that use `LocalBusiness`» «or any other type of `Organization` structured data are ineligible for star review feature.» | accepted в границах цитаты: правило о самоотзывах называет `LocalBusiness` и `Organization`, а не `Product` |
| Рейтинг обязан приходить прямо от пользователей, редакторская оценка запрещена | A | `GOOGLE-REVIEW-SNIPPET`: «If the review snippet is for a local business or an organization, you must follow these additional guidelines:» «Ratings must be sourced directly from users.» | accepted только для `LocalBusiness` и `Organization`. Подписанная редакторская оценка товара в обзоре этим правилом не запрещена |
| Правильная разметка гарантирует расширенный сниппет | — | `GOOGLE-SD-POLICIES`: «Google does not guarantee that your structured data will show up in search results,» «even if your page is marked up correctly according to the Rich Results Test.» | rejected: эффект от разметки не обещается |
| Расширенный сниппет товара возможен на любой странице с `Product` | — | `GOOGLE-PRODUCT`: «product rich results only support pages that focus on a single product» | rejected: главная или страница категории с блоком цен может не получить сниппет при верной разметке |
| Страница, где товар покупают, размечается как Product snippet | A | `GOOGLE-PRODUCT`: «Can customers purchase products from you?» «Consider adding merchant listing markup»; «To be eligible for the price drop enhancement, use Offer, not AggregateOffer.» | accepted: продающая страница получает разметку merchant listing. Партнёрский сайт товар не продаёт, поэтому для него это неприменимо; вывод скилла, у Google его нет |
| Плюсы и минусы (`positiveNotes`, `negativeNotes`) ставятся на любую страницу товара | — | `GOOGLE-PRODUCT`: «Only editorial product review pages are eligible for the pros and cons appearance in Search» … «not merchant product pages or customer product reviews.» | rejected: только редакционный обзор |
| Рекомендуемые свойства стоит заполнять | A | `GOOGLE-SD-POLICIES`: «The more recommended properties that you provide, the higher quality the result is to users.» | accepted только для данных, которые есть на странице и правдивы. Пропуск рекомендуемого свойства даёт предупреждение, ложное значение даёт ручную меру |

## Reading a Search Console notice

Порядок разбора письма или отчёта о структурированных данных, выведенный из таблицы выше:

1. Критический пункт или нет. Некритический пункт расширенный сниппет не отключает. Письмо Search Console 2026-11-05 предупреждает, что такой пункт «could be reclassified as critical in the future»; поэтому при письме о критической ошибке требования перечитываются заново.
2. `Project constraints` в `domain.md` проекта. Запрет проекта на тип или свойство закрывает пункт: расхождение с советом Search Console называется в ответе, разметка не добавляется.
3. Production. Что стоит в `application/ld+json` на адресах из отчёта. Отчёт называет тип, а не источник в коде, а один тип может приходить из двух шаблонов.
4. Рекомендуемое свойство заполняется только данными, видимыми на этой странице. Нет таких данных — пункт закрывается как ожидаемый.
