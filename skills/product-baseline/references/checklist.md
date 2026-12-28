# Product baseline checklist

Единственный источник пунктов `/product-baseline`: kickoff отбирает пункты только отсюда, по ответам [§Profile questions](#profile-questions), и своих не добавляет. Факты с датой, сроком, ценой или статистикой лежат в [law.md](law.md), [vendors.md](vendors.md) и [benchmarks.md](benchmarks.md); источники — в [sources.md](sources.md).

Колонки пункта:

- `id` — `<block>.<n>`, номера в блоке подряд с 1; опубликованный id не переиспользуется и не перенумеровывается.
- `check` — одно требование. Правовой пункт называет юрисдикцию; пункт, который держится на толковании нормы исследованием, а не на её цитате, несёт пометку «(толкование, не цитата)» и владельца `author`.
- `applies` — `all` либо флаги профиля: `+` — и, `, ` — или, `!` — не.
- `stage` — по [§Stages](#stages).
- `severity` — уровень по [§Severity scale](#severity-scale), затем ` — ` и обоснование.
- `owner` — владелец по умолчанию по [§Owners](#owners); kickoff переносит его в план, автор правит там.
- `how` — чем проверяется, по [§How](#how), через `, `.
- `sources` — id из `sources.md` и ссылки на факты `law:<id>`, `vendors:<id>`, `benchmarks:<id>`, через `, `.

Правовые пункты — не юридическая консультация: применимость к конкретному бизнесу решает автор.

## Profile questions

| flag | question | yes means |
|---|---|---|
| consumers | Продаёт ли продукт частным лицам? | среди клиентов есть потребители — люди, которые покупают не для бизнеса |
| business | Есть ли клиенты-компании (B2B)? | продукт продаётся организациям или командам |
| eu | Есть ли пользователи в ЕС или ЕЭЗ? | продукт доступен жителям ЕС/ЕЭЗ и не блокирует их |
| uk | Есть ли пользователи в Великобритании? | продукт доступен жителям Великобритании и не блокирует их |
| us | Есть ли пользователи в США? | продукт доступен жителям США и не блокирует их |
| california | Есть ли пользователи в Калифорнии? | продукт доступен жителям Калифорнии и не блокирует их |
| paid | Берёт ли продукт деньги хотя бы за что-то? | есть платный тариф, разовая покупка или платная функция |
| subscription | Есть ли подписка с автопродлением или trial, который переходит в платный? | списания повторяются без нового действия пользователя |
| mor | Принимает ли платежи Merchant of Record (Paddle и подобные)? | для покупателя продавцом выступает MoR, он же считает налоги и ведёт возвраты |
| own-billing | Принимает ли продукт платежи через свой аккаунт процессора (Stripe и подобные)? | продавец — сам бизнес, процессор только проводит платёж |
| store-billing | Продаются ли покупки или подписки внутри приложения через Apple или Google? | часть оплат идёт через in-app purchases магазина |
| mobile | Есть ли нативное мобильное приложение или оно планируется? | приложение опубликовано или будет опубликовано в App Store или Google Play |
| landing | Есть ли маркетинговая посадочная страница? | у продукта есть страница, которая продаёт его до входа |
| accounts | Создают ли пользователи аккаунты? | есть регистрация и вход |
| ugc | Видят ли пользователи контент, созданный другими пользователями? | комментарии, профили, общие материалы или иной контент одного пользователя виден другим |
| children | Вероятно ли, что продуктом пользуются люди младше 18 лет, в том числе младше 13? | продукт не закрыт от несовершеннолетних, и они в нём вероятны, даже если он сделан не для них |
| micro | Меньше ли 10 человек в компании и годовой оборот не больше €2 млн? | компания — микропредприятие в смысле EAA Art. 4(5) |
| email | Отправляет ли продукт письма сам? | письма аккаунта, оплаты или маркетинга уходят с домена продукта |

## Severity scale

| Level | Definition |
|---|---|
| `high` | нарушает действующее правовое требование или правило магазина; теряет данные; пользователь не может дойти до поддержки или отменить платёж |
| `medium` | работает, но добавляет трение или риск; или `high` только для части пользователей |
| `low` | косметика, слабое отклонение от практики |

## Owners

- `backend` — серверная часть продукта: схема данных, API, фоновые задачи, письма.
- `client` — интерфейс продукта: web-клиент и мобильное приложение.
- `ops` — инфраструктура, конфигурация сервисов, мониторинг, DNS.
- `author` — решение бизнеса или правовое решение; делает автор продукта или тот, кого он назначит.
- `/mobile-app store android`, `/mobile-app store ios` — карточка и правила магазина, исполняет соседний скилл `/mobile-app`.
- `/landing audit <page>` — посадочная страница бизнеса, исполняет соседний скилл `/landing`.

## How

- `code` — видно в исходниках продукта.
- `config` — видно в конфигурации сервиса, DNS или SDK.
- `page` — видно на странице продукта или сайта.
- `dashboard` — видно в консоли вендора или инструменте команды.
- `owner` — ответ автора: документ, процесс, решение.

## Stages

- `foundation` — позднее добавление требует миграции данных, смены схемы или переписывания уже работающего потока.
- `launch` — должно быть до первого внешнего пользователя, но добавляется без переделки.
- `growth` — после запуска.
- `retired` — пункт выведен: `check` начинается с причины, id больше не используется.

## Items

### feedback

| id | check | applies | stage | severity | owner | how | sources |
|---|---|---|---|---|---|---|---|
| feedback.1 | Постоянная точка входа «Сообщить о проблеме» есть на каждом экране — в меню, footer или разделе помощи, на одном и том же месте | all | foundation | high — без неё пользователь не доходит до поддержки, а сам о проблеме сообщает меньшинство | client | page | M1-HELP-FEEDBACK, GOVUK-FEEDBACK, POSTHOG-RELEASING, IH-SAAS-LAUNCH, SAAS-STARTUP-CHECKLIST, APPLE-GL, WCAG-22, benchmarks:contact-support-share |
| feedback.2 | Экран ошибки (error boundary, страница сбоя) несёт форму отчёта, привязанную к id события ошибки | all | launch | medium — пользователь в этот момент знает, что сломалось, а отчёт сразу связан с trace | client | code | SENTRY-FEEDBACK, SENTRY-FEEDBACK-PRODUCT, SENTRY-FEEDBACK-NEXTJS |
| feedback.3 | Отчёт сам прикладывает URL или экран, браузер, OS и устройство, время, id пользователя и ссылку на событие ошибки; от пользователя обязателен только текст | all | launch | medium — шаги воспроизведения пользователь описывает плохо, собранный контекст их заменяет | client | code | SENTRY-FEEDBACK-PRODUCT, SENTRY-FEEDBACK-NEXTJS, SENTRY-FEEDBACK-CONFIG, JAM-DOCS, MARKER-PRICING, BUGZILLA-GUIDE, vendors:sentry-user-feedback, vendors:jam, vendors:marker-io |
| feedback.4 | Поле email в форме для невошедшего пользователя подписано: зачем оно, сколько хранится, ссылка на privacy policy; ЕС: цель и срок при сборе требует GDPR Art. 13 | all | launch | medium — без email нельзя ответить, а без цели и срока сбор в ЕС нарушает Art. 13 | client | page | SENTRY-FEEDBACK-CONFIG, GDPR, law:gdpr-transparency |
| feedback.5 | Снимок экрана прикладывается только действием пользователя; replay маскирует текст и поля ввода по умолчанию | all | launch | medium — снимок сам не маскируется, а на экране бывают чужие и платёжные данные | client | code, config | SENTRY-FEEDBACK, SENTRY-REPLAY-PRIVACY, GDPR-INFO, law:gdpr-minimisation |
| feedback.6 | Срок хранения отчётов и вложений определён и исполняется; ЕС: хранить не дольше необходимого требует GDPR Art. 5(1)(e) | all | growth | low — нарушение всплывает только при проверке или запросе субъекта | backend | code, config | GDPR-INFO, law:gdpr-minimisation |
| feedback.7 | Жалоба на конкретный элемент контента и блокировка пользователя доступны внутри продукта | ugc | foundation | high — Apple 1.2 и политика Google Play о UGC требуют обоих, а жалобы и блокировки закладываются в схему данных | backend | code | APPLE-GL, GP-UGC |
| feedback.8 | «Сообщить о проблеме» живёт отдельно от запроса оценки в магазине: перед системным диалогом оценки нет вопроса «нравится ли вам приложение» | mobile | launch | medium — Google запрещает вопросы перед карточкой оценки, Apple запрещает собственные запросы оценки | client | code | GP-INAPP-REVIEW, APPLE-GL |
| feedback.9 | Feature requests собираются там, где дубликаты сливаются в голоса (доска голосования или тег в inbox), а не в issue tracker | all | growth | low — в issue tracker дубликаты запросов становятся мусором | author | dashboard | POSTHOG-CUSTOMER-SUPPORT, CANNY-PRICING, FEATUREBASE-PRICING, FIDER, vendors:canny, vendors:featurebase, vendors:fider |

### support

| id | check | applies | stage | severity | owner | how | sources |
|---|---|---|---|---|---|---|---|
| support.1 | Опубликован контакт поддержки (email или форма), который доходит до человека; страница поддержки открыта без входа и без регистрации в стороннем сервисе | all | launch | high — пользователь, который не может войти, иначе до поддержки не доходит | author | page | SLACK-MARKETPLACE, ASC-SUPPORT-URL, GP-USER-SUPPORT, APPLE-GL |
| support.2 | ЕС: у пользователей есть единая электронная точка контакта с выбором средства связи, и она не держится только на автоматике (толкование, не цитата: DSA Art. 12 обязывает посредника; хранит ли продукт контент пользователя и потому подпадает ли под DSA, решает автор) | eu+accounts, eu+ugc | launch | high — Art. 12 не делает исключения для малых компаний | author | page, owner | DSA, law:dsa-contact-points |
| support.3 | Целевой срок первого ответа и часы работы поддержки записаны и опубликованы; для платящих срок не дольше трёх рабочих дней | paid | launch | medium — срок в три рабочих дня обязателен для платных приложений и покупок в Google Play, для остальных платных продуктов это ориентир | author | page, owner | GP-USER-SUPPORT, SAAS-CTO-CHECKLIST, POSTHOG-CUSTOMER-SUPPORT, SLACK-MARKETPLACE, law:gp-support-response |
| support.4 | Все обращения — форма, email, отчёты error monitoring, отзывы — приходят в один triage inbox с уведомлением в чат команды и с дежурным на неделю | all | launch | medium — иначе отчёты теряются между каналами | ops | config, dashboard | LINEAR-TRIAGE, SENTRY-FEEDBACK-PRODUCT, POSTHOG-SUPPORT-HERO |
| support.5 | Шкала severity записана: потеря данных, неработающий продукт или чужие данные на экране прерывают работу, остальное идёт в план; между двумя уровнями берётся высший, а выбор поясняется | all | launch | medium — без шкалы срочным становится каждый отчёт или ни один | author | owner | SHAPEUP-BUGS, GITLAB-TRIAGE, ATL-SEVERITY |
| support.6 | Дубликаты сливаются в один issue, обращение ссылается на issue, число затронутых пользователей видно | all | growth | low — без этого не видна массовость проблемы и нечем ответить автору обращения | ops | dashboard | LINEAR-TRIAGE, POSTHOG-CUSTOMER-SUPPORT, HELPSCOUT-ISSUE-TRACKING |
| support.7 | Автор обращения узнаёт о решении: обращения помечены тегом проблемы, и после исправления или реализации запроса ответ получают все помеченные | all | growth | medium — без ответа пользователь не узнаёт, что проблема закрыта | author | owner, dashboard | HELPSCOUT-ISSUE-TRACKING, POSTHOG-CUSTOMER-SUPPORT, POSTHOG-SUPPORT-HERO, CANNY-STATUS-EMAILS, FEATUREBASE-PRICING |
| support.8 | Обращение об оплате — отдельная категория с приоритетом выше отчётов об ошибках | paid | launch | high — неотвеченное обращение об оплате становится chargeback | author | owner | STRIPE-DISPUTES, GP-REFUNDS |
| support.9 | Потоки разведены: ошибка, feature request, вопрос, жалоба на контент, оплата и уязвимость — у каждого свои поля, срок и адресат | all | launch | medium — общая форма не покрывает полей жалобы на контент и канала уязвимостей | client | page, config | BUGZILLA-GUIDE, POSTHOG-CUSTOMER-SUPPORT, GITHUB-ISSUE-TEMPLATES, RFC-9116, STRIPE-DISPUTES, DSA |
| support.10 | ЕС: уведомление о незаконном контенте принимается электронно с полями DSA Art. 16(2), отправитель получает подтверждение получения и решение, затронутый пользователь — statement of reasons по Art. 17 | eu+ugc | launch | high — обязанность любого провайдера hosting независимо от размера | author | code, owner | DSA, law:dsa-notice-action |
| support.11 | Карточка App Store: Support URL ведёт на реальные контакты — те же, что в продукте, — а ссылка на privacy policy в метаданных ведёт на опубликованную страницу | mobile | launch | high — оба поля обязательны для публикации | /mobile-app store ios | owner | ASC-SUPPORT-URL, APPLE-GL |
| support.12 | Карточка Google Play: email поддержки тот же, что в продукте, а ссылка на privacy policy в Play Console ведёт на опубликованную страницу | mobile | launch | high — оба поля обязательны для публикации | /mobile-app store android | owner | GP-USER-SUPPORT, GP-USER-DATA |
| support.13 | Посадочная страница ведёт к контакту поддержки и к «Сообщить о проблеме» без входа | landing | launch | medium — посетитель с проблемой не ищет контакт внутри продукта | /landing audit <page> | page | GOVUK-FEEDBACK, SLACK-MARKETPLACE |
| support.14 | Inline help и FAQ стоят в местах, где пользователи путаются | all | growth | low — снимает повторяющиеся обращения | client | page | GETTING-REAL, NNG-HEURISTICS |

### account-data

| id | check | applies | stage | severity | owner | how | sources |
|---|---|---|---|---|---|---|---|
| account-data.1 | Удаление аккаунта и связанных данных — одна операция backend, к которой ведут все входы (приложение, кабинет на сайте, публичная страница); деактивация удалением не считается | accounts | foundation | high — Apple не принимает деактивацию вместо удаления, а каскад удаления закладывается в схему | backend | code | APPLE-DELETION, GP-ACCOUNT-DELETION, GDPR, law:apple-account-deletion, law:gdpr-rights |
| account-data.2 | Google Play: есть публичная страница сайта, где удаление аккаунта и данных запрашивается без установки приложения | mobile+accounts | launch | high — правило Google Play для приложений с аккаунтами | author | page | GP-ACCOUNT-DELETION, law:gp-account-deletion |
| account-data.3 | Поток удаления аккаунта предупреждает, что подписка через Apple не отменяется сама, и ведёт на её отмену до удаления | accounts+store-billing | launch | medium — иначе списания продолжаются после удаления аккаунта | client | page | APPLE-DELETION |
| account-data.4 | ЕС: пользователь получает копию своих данных (Art. 15(3)) в структурированном машиночитаемом формате (Art. 20) — self-serve экспортом или процессом по запросу | eu+accounts | launch | medium — право действует, а ручная выгрузка срывает срок при росте числа запросов | author | code, owner | GDPR, law:gdpr-rights |
| account-data.5 | ЕС: запросы на доступ, исправление и удаление имеют канал приёма, журнал и срок исполнения — месяц, с продлением ещё на два | eu | launch | high — срок GDPR Art. 12(3) действует | author | owner | GDPR, GDPR-INFO, law:gdpr-response-deadline |
| account-data.6 | Великобритания: есть процедура рассмотрения жалоб о защите данных | uk | launch | medium — обязанность DUAA вступила в силу | author | owner, page | ICO-DUAA-COMMENCEMENT, law:uk-dp-complaints |
| account-data.7 | Калифорния: бизнес выше порогов CCPA исполняет права know, delete, correct, opt-out и limit — ответ за 45 дней, opt-out за 15 рабочих дней, сигнал GPC учитывается, ссылка «Do Not Sell or Share» стоит при продаже или передаче данных для рекламы | california | growth | medium — обязанность возникает только выше порогов выручки или числа жителей | author | owner, page | CA-AG-CCPA, CPPA-THRESHOLDS, law:ccpa |
| account-data.8 | США: сервис для детей до 13 лет или знающий, что собирает их данные, получает verifiable parental consent до сбора, даёт родителю доступ к данным и не хранит их дольше необходимого | us+children | foundation | high — COPPA действует, а согласие родителя закладывается в модель аккаунта | author | code, owner | ECFR-COPPA, FR-COPPA-2025, FTC-COPPA-FAQ, FTC-COPPA-2025-PR, FTC-COPPA-AGE-VERIFICATION, law:coppa |
| account-data.9 | ЕС: за ребёнка младше 16 лет (или национального возраста, не ниже 13) согласие на обработку даёт родитель (GDPR Art. 8) | eu+children | foundation | high — возраст и согласие родителя закладываются в модель аккаунта | author | code, owner | GDPR, law:gdpr-child-consent |
| account-data.10 | Великобритания: сервис, к которому вероятен доступ детей до 18 лет, следует Children's code — high privacy по умолчанию, минимум данных, геолокация выключена, без nudge techniques, возраст проверяется | uk+children | foundation | high — настройки по умолчанию и проверка возраста закладываются в модель аккаунта | author | code, owner | ICO-CHILDRENS-CODE, UK-DPA-123 |
| account-data.11 | B2B: модель данных с первого дня знает команды или организации, личность пользователя привязана к tenant | business | foundation | medium — команды, добавленные позже, требуют миграции данных | backend | code | SAAS-CTO-CHECKLIST, AWS-SAAS-LENS |

### legal-pages

| id | check | applies | stage | severity | owner | how | sources |
|---|---|---|---|---|---|---|---|
| legal-pages.1 | Privacy policy лежит на стабильном публичном адресе страницы HTML (не PDF, без блокировки по стране), ссылка на неё есть в footer сайта и внутри приложения | all | launch | high — без неё приложение не проходит review магазинов, а сбор данных в ЕС незаконен | author | page | GP-USER-DATA, APPLE-GL, STRIPE-ATLAS-RISK, GDPR, law:gdpr-transparency |
| legal-pages.2 | Privacy policy описывает фактические данные, цели, получателей (включая вендоров), срок хранения, права и путь удаления и отзыва согласия; ЕС: состав GDPR Art. 13; политика пересматривается при новом вендоре или потоке данных | all | launch | high — неточная политика хуже отсутствующей | author | page | GDPR, APPLE-GL, GP-USER-DATA, SLACK-MARKETPLACE, STRIPE-ATLAS-RISK, law:gdpr-transparency |
| legal-pages.3 | Terms of Service опубликованы до приёма первого платежа | paid | launch | high — без ToS эквайер вряд ли одобрит приём платежей | author | page | STRIPE-ATLAS-RISK |
| legal-pages.4 | Принятие ToS записывается с датой, временем и версией | accounts | foundation | medium — запись нужна в споре и при chargeback, а поле закладывается в схему | backend | code | STRIPE-ATLAS-RISK |
| legal-pages.5 | Страница возвратов опубликована рядом с checkout и согласована с политикой MoR или магазина | paid | launch | medium — щедрый и понятный возврат дешевле спора | author | page | STRIPE-ATLAS-RISK, PADDLE-REFUND-POLICY, vendors:paddle |
| legal-pages.6 | ЕС: имя, географический адрес, email для быстрой связи, регистрационный номер и VAT ID поставщика доступны постоянно (e-Commerce Directive Art. 5; Германия — DDG § 5) (толкование, не цитата: обязанность лежит на поставщике, учреждённом в стране ЕС) | eu | launch | medium — требование к поставщику из ЕС, вне ЕС его объём решает автор | author | page | EU-ECD, DE-DDG-5 |
| legal-pages.7 | ЕС: ссылки на платформу ODR нет ни в footer, ни в условиях | eu+consumers | launch | low — регламент об ODR отменён, ссылка ведёт в никуда | author | page | EU-ODR-REPEAL, law:eu-odr-repeal |
| legal-pages.8 | ЕС: бизнес вне ЕС письменно назначает представителя в ЕС по GDPR Art. 27 (толкование, не цитата: подпадает ли бизнес под Art. 3(2) и неприменимо ли исключение для «occasional» обработки, решает автор) | eu | launch | medium — обязанность есть, если бизнес вне ЕС предлагает услуги людям в ЕС | author | owner | GDPR, law:gdpr-eu-representative |
| legal-pages.9 | ЕС: провайдер без учреждения в ЕС письменно назначает юридического представителя по DSA Art. 13 (толкование, не цитата: подпадает ли продукт под DSA, решает автор) | eu+accounts, eu+ugc | launch | medium — обязанность есть у посредника вне ЕС с пользователями в ЕС | author | owner | DSA, law:dsa-legal-representative |
| legal-pages.10 | ЕС: назначена единая точка контакта для органов власти ЕС по DSA Art. 11 (толкование, не цитата: подпадает ли продукт под DSA, решает автор) | eu+accounts, eu+ugc | launch | medium — Art. 11 не делает исключения для малых компаний | author | owner | DSA, law:dsa-contact-points |
| legal-pages.11 | ЕС: ограничения контента и правила модерации изложены в условиях ясным и однозначным языком (DSA Art. 14) | eu+ugc | launch | medium — требование действует для сервисов с контентом пользователей | author | page | DSA, law:dsa-terms |

### consent

| id | check | applies | stage | severity | owner | how | sources |
|---|---|---|---|---|---|---|---|
| consent.1 | ЕС: до согласия на устройство пишется и с него читается только строго необходимое; аналитика, реклама и пиксели запускаются после согласия (ePrivacy Art. 5(3)) | eu | foundation | high — требование действует, а добавленный позже gate переписывает инициализацию аналитики | author | code, config | EPRIVACY, EDPB-COOKIE-TASKFORCE, law:eprivacy-cookie-consent |
| consent.2 | ЕС: окно согласия даёт отказ на том же слое, что и согласие, без pre-ticked и cookie wall; legitimate interest не основание для cookie; «essential» — только строго необходимые | eu | launch | high — позиция EDPB: иначе согласие недействительно | author | page | EDPB-COOKIE-TASKFORCE, EDPB-CONSENT-05-2020, law:edpb-cookie-banner |
| consent.3 | ЕС: постоянная ссылка или значок «Cookie settings» отзывает согласие так же легко, как оно дано | eu | launch | medium — отзыв сложнее согласия нарушает GDPR Art. 7(3) | author | page | EDPB-COOKIE-TASKFORCE, EDPB-CONSENT-05-2020, law:edpb-cookie-banner |
| consent.4 | ЕС: после отзыва согласия данные, которые обрабатывались только на согласии, удаляются; молча перейти на другое основание нельзя | eu | growth | medium — нарушение проявляется только при отзыве | author | code, owner | EDPB-CONSENT-05-2020 |
| consent.5 | Великобритания: аналитика без согласия — только в рамках statistical exception: агрегированная статистика использования, ясная информация и простой отказ, провайдер — processor, без записей отдельных посетителей и без рекламы | uk | launch | medium — вне условий исключения аналитике нужно согласие | author | config, page | ICO-COOKIE-EXCEPTIONS, UK-DUAA-112, ICO-DUAA-COMMENCEMENT, law:uk-cookie-exceptions |
| consent.6 | Франция: аналитика без согласия — только в рамках исключения CNIL: измерение аудитории для самого издателя, анонимная статистика, без отслеживания навигации человека и без сведения с другими данными | eu | growth | low — касается пользователей во Франции | author | config | CNIL-AUDIENCE, law:cnil-audience-exemption |
| consent.7 | Google Ads или аудитории GA4 для пользователей ЕЭЗ, Великобритании и Швейцарии: согласие собирается, сигналы consent mode v2 (`ad_user_data`, `ad_personalization`) передаются, записи согласия хранятся | eu, uk | launch | medium — требование политики Google к рекламным функциям | author | config | GOOGLE-EU-UCP, GOOGLE-ADS-CONSENT-MODE, GOOGLE-ADS-CONSENT-PARAMS, law:google-eu-ucp |
| consent.8 | Великобритания: встроенное видео (YouTube) не ставит хранилище до нажатия play, а под ним сказано, что будет после | uk | growth | low — ICO прямо называет embed как отдельный случай | author | code | ICO-COOKIE-EXCEPTIONS |

### billing

| id | check | applies | stage | severity | owner | how | sources |
|---|---|---|---|---|---|---|---|
| billing.1 | ЕС: кнопка заказа подписана «order with obligation to pay» или однозначным эквивалентом | eu+consumers+paid | launch | high — иначе договор потребителя не связывает | author | page | EU-CRD, law:eu-order-button |
| billing.2 | ЕС: если услуга начинается в 14-дневный срок отказа, получено явное согласие с признанием потери права (digital content) или оговорена пропорциональная оплата (digital service), и это отражено в подтверждении (толкование, не цитата: относится ли продукт к digital content или к digital service, решает автор) | eu+consumers+paid | foundation | high — согласие записывается при покупке, без него потребитель не платит за поставленное | author | code, owner | EU-CRD, law:eu-withdrawal-right |
| billing.3 | ЕС: функция отказа от договора с надписью «withdraw from contract here» или эквивалентом видна в онлайн-интерфейсе и легко доступна | eu+consumers+paid | launch | high — требование CRD Art. 11a действует | author | code, page | EU-CRD-2023-2673, law:eu-withdrawal-button |
| billing.4 | ЕС: подтверждение договора приходит на durable medium (email) с условиями, информацией о праве отказа и записью согласия | eu+consumers+paid | launch | high — требование CRD Art. 8(7) действует | author | code | EU-CRD, law:eu-contract-confirmation |
| billing.5 | Отмена подписки — self-serve в продукте, без обращения в поддержку, на всех рынках (толкование, не цитата: так требует закон Калифорнии, к тому же ведут предложения ЕС, Великобритании и FTC) | subscription | launch | high — пользователь, который не может отменить подписку, не может остановить платёж | author | code, page | CA-ARL, EC-DFA-QANDA, UK-SUBS-RESPONSE, FR-NEGATIVE-OPTION-ANPRM, law:ca-arl-cancel, law:eu-dfa, law:uk-dmcc-subscriptions, law:ftc-negative-option |
| billing.6 | Калифорния: подписка, оформленная онлайн, отменяется онлайн, по желанию и без задерживающих шагов — заметной прямой ссылкой или кнопкой в аккаунте или настройках; retention offer допустим только рядом с постоянно видимой «click to cancel» | subscription+california | launch | high — требование ARL действует | author | page | CA-ARL, law:ca-arl-cancel |
| billing.7 | Калифорния: условия автопродления и цена после trial показаны ясно до покупки, получено явное согласие, отправлено подтверждение; запись согласия хранится не меньше трёх лет или год после расторжения, если это дольше | subscription+california | foundation | high — требование действует, а запись согласия закладывается в схему | author | code, page | CA-ARL, law:ca-arl-consent |
| billing.8 | Калифорния: ежегодное напоминание для годовых планов, уведомление о смене цены за 7–30 дней, уведомление перед продлением годового срока за 15–45 дней и перед концом trial длиннее 31 дня за 3–21 день | subscription+california | launch | high — требование ARL действует | author | code | CA-ARL, law:ca-arl-notices |
| billing.9 | Великобритания: напоминания перед продлением, 14-дневный cooling-off после trial и после продления договора от 12 месяцев, выход онлайн для подписавшихся онлайн | uk+consumers+subscription | growth | medium — режим DMCC ещё не вступил в силу | author | code, owner | UK-SUBS-RESPONSE, UK-SUBS-DRAFT-SI, law:uk-dmcc-subscriptions |
| billing.10 | ЕС: активное подтверждение перед переходом trial в платный договор, информация до конца trial и до автопродления, отмена без confirmshaming | eu+consumers+subscription | growth | low — Digital Fairness Act пока только предложение | author | code, page | EC-DFA-QANDA, EC-DFA-PR, law:eu-dfa |
| billing.11 | Webhooks платёжного провайдера обрабатываются идемпотентно и терпят задержку, дубли и любой порядок событий | own-billing | foundation | high — иначе состояние оплаты в продукте расходится с реальным | backend | code | STRIPE-GO-LIVE |
| billing.12 | Режим live не опирается на объекты sandbox, ключи ротированы перед запуском | own-billing | launch | medium — объект sandbox в live ломает оплату у первых клиентов | backend | config | STRIPE-GO-LIVE |
| billing.13 | Statement descriptor узнаваем — домен или имя бизнеса | own-billing | launch | medium — непонятная строка в выписке ведёт к спорам | author | config | STRIPE-DISPUTES |
| billing.14 | Повторные попытки списания (dunning) включены, и решено, что происходит с подпиской после последней — cancel, pause или past_due | subscription | launch | medium — involuntary churn даёт заметную долю оттока подписок | backend | config | STRIPE-SMART-RETRIES, PADDLE-DUNNING, vendors:stripe-smart-retries, vendors:paddle-retain, benchmarks:involuntary-churn |
| billing.15 | MoR: продуктовые условия, поддержка и страница возвратов остаются за продавцом и согласованы с условиями MoR; налоги, PCI и chargeback ведёт MoR | mor | launch | medium — расхождение условий продавца и MoR путает покупателя | author | page, owner | PADDLE-MOR, PADDLE-BUYER-TERMS, PADDLE-REFUND-POLICY, vendors:paddle |
| billing.16 | Lemon Squeezy не выбирается для нового продукта, а существующий продукт переезжает до закрытия сервиса | mor | launch | high — после закрытия сервиса платежи прекращаются | author | owner | LEMONSQUEEZY-MOR, vendors:lemon-squeezy |
| billing.17 | Покупки в магазинах: поддержка направляет возврат за покупку в App Store на reportaproblem.apple.com, а возвраты Google Play решает сам разработчик | store-billing | launch | medium — неверный адрес возврата затягивает обращение | author | owner | APPLE-REFUND, GP-REFUNDS |
| billing.18 | Платная подписка открывает MCP-коннектор: данные пользователя в продукте доступны его AI-ассистенту, а авторизация коннектора по спецификации MCP — OAuth 2.1 resource server с Protected Resource Metadata (RFC 9728) (толкование, не цитата: ценность коннектора для конкретного продукта и его место в тарифе решает автор; требование автора 2026-12-06) | paid+accounts | growth | low — дополнительный плюс тарифа; генерацию оплачивает ассистент пользователя, а не ключ продукта | author | owner | MCP-AUTHORIZATION |

### email

| id | check | applies | stage | severity | owner | how | sources |
|---|---|---|---|---|---|---|---|
| email.1 | Домен отправки: SPF и DKIM, DMARC не ниже p=none с выравниванием From, TLS, прямая и обратная запись DNS | email | launch | high — Gmail и Yahoo отклоняют почту без аутентификации | ops | config | GMAIL-SENDER, GMAIL-SENDER-FAQ, YAHOO-SENDER, law:gmail-yahoo-senders |
| email.2 | Маркетинговые письма несут one-click unsubscribe по RFC 8058 (HTTPS URI, List-Unsubscribe-Post, оба заголовка под подписью DKIM, POST без cookie и redirect), отписка исполняется за 48 часов | email | launch | medium — Gmail и Yahoo требуют этого от массовых отправителей, ниже их порога это рекомендация | backend | code | RFC-8058, GMAIL-SENDER, GMAIL-SENDER-FAQ, YAHOO-SENDER, law:gmail-yahoo-senders |
| email.3 | Доля жалоб на спам держится ниже 0,3 % и видна в Postmaster Tools | email | growth | medium — выше порога Gmail и Yahoo режут доставку | ops | dashboard | GMAIL-SENDER, YAHOO-SENDER, law:gmail-yahoo-senders |
| email.4 | ЕС: маркетинговое письмо клиенту без отдельного согласия — только о своих похожих продуктах, с бесплатной возможностью отказаться при сборе адреса и в каждом письме (ePrivacy Art. 13(2)) | eu+email | launch | high — требование действует | author | page, code | EPRIVACY-2002, law:eprivacy-soft-opt-in |
| email.5 | США: маркетинговое письмо с точными заголовками и темой, пометкой рекламы, почтовым адресом отправителя и отпиской, которая работает 30 дней и исполняется за 10 рабочих дней (CAN-SPAM) | us+email | launch | medium — транзакционные письма от большинства требований освобождены | author | code | FTC-CAN-SPAM, law:can-spam |
| email.6 | Письма аккаунта и транзакционные письма уходят со своего домена и отправителя, а не с отправителя платформы по умолчанию | email | launch | medium — отправитель платформы по умолчанию выглядит как чужой и чаще попадает в спам | ops | config | FIREBASE-LAUNCH |
| email.7 | Аккаунт: письмо welcome и письмо сброса пароля | accounts+email | launch | high — без сброса пароля пользователь теряет доступ к аккаунту | backend | code | POSTMARK-TRANSACTIONAL |
| email.8 | Платёж: квитанция на каждое списание и письмо о возврате | own-billing+email | launch | medium — без квитанции платёж в выписке выглядит незнакомым | backend | code, config | POSTMARK-TRANSACTIONAL, STRIPE-CUSTOMER-EMAILS |
| email.9 | Неудачный платёж: письмо на каждую неудачу со ссылкой на обновление способа оплаты; истекающая карта — письмо за месяц до срока | subscription+own-billing | launch | medium — без писем неудачный платёж становится involuntary churn | backend | config | STRIPE-CUSTOMER-EMAILS, STRIPE-REVENUE-RECOVERY, POSTMARK-TRANSACTIONAL, vendors:stripe-billing-emails, benchmarks:involuntary-churn |
| email.10 | Конец trial: напоминание за 7 дней до первого списания | subscription+email | launch | medium — списание без напоминания ведёт к возвратам и спорам | backend | code | STRIPE-CUSTOMER-EMAILS, vendors:stripe-billing-emails |
| email.11 | Подтверждение отмены подписки | subscription+email | launch | medium — без него пользователь не уверен, что списаний больше не будет | backend | code | STRIPE-REVENUE-RECOVERY, STRIPE-CUSTOMER-EMAILS |
| email.12 | ЕС: после отказа от договора через функцию отказа приходит подтверждение получения на durable medium | eu+consumers+paid | launch | high — требование CRD Art. 11a действует | author | code | EU-CRD-2023-2673, law:eu-withdrawal-button |
| email.13 | Все формы проверены end-to-end, включая ответные письма и защиту от спама | email | launch | low — сломанная форма молча теряет обращения | ops | owner | WEBSITE-LAUNCH-CHECKLIST |

### trust

| id | check | applies | stage | severity | owner | how | sources |
|---|---|---|---|---|---|---|---|
| trust.1 | `/.well-known/security.txt` отдаётся по HTTPS с полями `Contact` и `Expires` меньше года вперёд, и есть напоминание его продлить | all | launch | medium — без канала исследователь не сообщает об уязвимости | ops | config | RFC-9116 |
| trust.2 | HTTPS везде, HTTP перенаправляется, cookie сессии с флагами Secure, HttpOnly и SameSite | all | launch | high — без них сессию перехватывают | ops | config | MOZILLA-WEBSEC, FRONTEND-CHECKLIST |
| trust.3 | Security headers: HSTS, `X-Content-Type-Options: nosniff`, CSP с `frame-ancestors`, `Referrer-Policy`; `Server` и `X-Powered-By` убраны; строгие COEP и COOP — только после проверки платёжной формы | all | launch | medium — заголовки закрывают целые классы атак ценой конфигурации | ops | config | OWASP-SECURE-HEADERS, MOZILLA-WEBSEC, VERCEL-PROD-CHECKLIST |
| trust.4 | Ответы об ошибках без stack trace и без режима verbose | all | launch | medium — stack trace раскрывает устройство системы | backend | code, config | FRONTEND-CHECKLIST, WEBSITE-LAUNCH-CHECKLIST, OWASP-TOP10-2025 |
| trust.5 | Секреты не лежат в репозитории и клиенте, токены не пишутся в лог, ключи ротированы перед запуском | all | launch | high — утёкший ключ даёт доступ к данным и деньгам | ops | config, code | STRIPE-GO-LIVE, SLACK-MARKETPLACE, GRUNTWORK-PROD-INFRA |
| trust.6 | Пароли по NIST SP 800-63B-4: не короче 15 символов без MFA и 8 с MFA, максимум не меньше 64, без правил состава и плановой смены, с проверкой по blocklist, менеджеры паролей и вставка разрешены, passkey предложен | accounts | foundation | medium — правила пароля и второй фактор закладываются в схему аутентификации | backend | code | NIST-800-63B-4 |
| trust.7 | У всех, кто имеет доступ к production и консолям вендоров, свои учётные записи с MFA | all | launch | high — общий пароль без MFA — самый короткий путь к production | ops | dashboard | GRUNTWORK-CHECKLIST, FIREBASE-LAUNCH |
| trust.8 | Все внешние сервисы зарегистрированы на групповой адрес, у каждого больше одного владельца | all | launch | medium — с уходом человека или блокировкой личной почты сервисы теряются | author | owner | SAAS-CTO-CHECKLIST, FIREBASE-LAUNCH |
| trust.9 | Rate limiting стоит на входе, отправке писем и дорогих endpoint, строже — на сбросе пароля и SMS | all | launch | high — скрипт на сбросе пароля через SMS тратит тысячи долларов за минуты | backend | code, config | OWASP-API4-2023, VERCEL-PROD-CHECKLIST, SRE-LAUNCH-CHECKLIST |
| trust.10 | Регистрация, вход и сброс пароля защищены от ботов (Turnstile, App Check или аналог) | accounts | launch | medium — без защиты боты создают аккаунты и тратят письма | backend | code | FIREBASE-LAUNCH, CF-TURNSTILE, vendors:cloudflare-turnstile |
| trust.11 | Код проверен по OWASP Top 10 до запуска | all | launch | medium — Broken Access Control стоит первым в списке | author | owner | OWASP-TOP10-2025, GRUNTWORK-CHECKLIST |
| trust.12 | Уязвимые зависимости отслеживаются автоматически (Dependabot или аналог), лицензии зависимостей проверены | all | growth | medium — известная уязвимость в зависимости эксплуатируется без усилий | ops | config | MERCARI-PRR, GRUNTWORK-CHECKLIST, MTDVIO-SPA |
| trust.13 | Вход не держится на одном внешнем провайдере: кроме входа через Google или Apple есть email с паролем по trust.6, и аккаунт находится по email, а не только по идентификатору провайдера (требование автора 2026-12-06) | accounts | foundation | high — провайдер вправе отозвать доступ приложения или его токены, и тогда не войдёт никто; пароль и связь identity с аккаунтом закладываются в модель аккаунта | backend | code | GOOGLE-OAUTH-POLICIES, NIST-800-63B-4 |

### accessibility

| id | check | applies | stage | severity | owner | how | sources |
|---|---|---|---|---|---|---|---|
| accessibility.1 | ЕС: путь к договору с потребителем — страница с ценами, регистрация, checkout, управление подпиской — отвечает требованиям доступности EAA (толкование, не цитата: какие части продукта входят в «e-commerce services», решает автор) | eu+consumers+!micro | launch | high — EAA применяется к e-commerce services; микропредприятия освобождены | author | page, owner | EAA, law:eaa-ecommerce |
| accessibility.2 | ЕС: заявление о доступности — как услуга отвечает требованиям Annex I — стоит в общих условиях или равноценном документе | eu+consumers+!micro | launch | medium — требование EAA Art. 13(2) и Annex V | author | page | EAA, law:eaa-statement |
| accessibility.3 | Целевой уровень доступности — WCAG 2.2 AA | all | launch | medium — 2.2 AA покрывает 2.1 AA и добавляет критерии для форм и входа | client | page | WCAG-22 |
| accessibility.4 | Ключевые потоки проходят с клавиатуры и со screen reader | all | launch | medium — без этого часть пользователей не завершает покупку | client | page | MTDVIO-SPA, FRONTEND-CHECKLIST |
| accessibility.5 | Помощь и контакт стоят в одном и том же месте на каждой странице (WCAG 2.2, 3.2.6 Consistent Help) | all | launch | low — критерий уровня A, совпадает с feedback.1 | client | page | WCAG-22 |
| accessibility.6 | Вход не требует когнитивного теста: менеджер паролей и вставка работают (WCAG 2.2, 3.3.8 Accessible Authentication) | accounts | launch | medium — заблокированная вставка отсекает пользователей менеджеров паролей | client | page | WCAG-22, NIST-800-63B-4 |
| accessibility.7 | США: путь покупки проверен на доступность, чтобы снизить риск исков ADA (толкование, не цитата: онлайн-бизнес и ADA Title III — вопрос юрисдикции суда) | us+consumers | growth | medium — число исков о доступности сайтов в федеральных судах растёт | author | page, owner | SEYFARTH-ADA-2025, benchmarks:ada-website-suits |

### observability

| id | check | applies | stage | severity | owner | how | sources |
|---|---|---|---|---|---|---|---|
| observability.1 | Error tracking стоит на клиенте и на сервере, каждый `deploy` помечен release | all | launch | high — сам о проблеме сообщает меньшинство, остальные ошибки без мониторинга не видны | ops | config | SENTRY-RELEASES, MTDVIO-SPA, MERCARI-PRR, benchmarks:contact-support-share |
| observability.2 | Source maps загружаются в error tracker при сборке | all | launch | medium — без них stack trace клиента нечитаем | ops | config | SENTRY-SOURCEMAPS, MTDVIO-SPA |
| observability.3 | SDK мониторинга явно задаёт сбор персональных данных: IP, console log, внутренний id вместо email; `dataCollection` не оставлен по умолчанию | all | launch | medium — по умолчанию Sentry шлёт IP и console log, а незаданный `dataCollection` собирает больше | client | config | SENTRY-DATA-COLLECTED, SENTRY-SCRUBBING, SENTRY-DATACOLLECTION-BLOG |
| observability.4 | Логи собраны в одном месте и не содержат персональных данных, токенов и данных карт | all | launch | medium — логи утекают через вендоров и доступы команды | ops | config | STRIPE-GO-LIVE, MERCARI-PRR, SLACK-MARKETPLACE, VERCEL-PROD-CHECKLIST |
| observability.5 | Внешний uptime-check из нескольких регионов поднимает alert после нескольких сбоев подряд | all | launch | high — без него о падении узнают от пользователей | ops | config, dashboard | SENTRY-UPTIME, INCREMENT-ONCALL, vendors:sentry-uptime, vendors:upptime, vendors:uptime-kuma, vendors:better-stack |
| observability.6 | Alert приходит в канал, который владелец читает постоянно, и проверен тестовым сигналом; сам мониторинг тоже под наблюдением | all | launch | high — у GitLab в 2017 письма об ошибках backup отклонялись незамеченными | ops | config | GITLAB-2017-OUTAGE, INCREMENT-ONCALL, SRE-LAUNCH-CHECKLIST |
| observability.7 | Alert стоит на долю ответов 5xx, исчерпание ресурсов и денежно значимые сбои | all | launch | medium — неудачный платёж и кончающийся диск должны будить раньше пользователей | ops | config | MTDVIO-SERVERSIDE, SRE-LAUNCH-CHECKLIST |
| observability.8 | Человека будит только симптом, видимый пользователю; медленная проблема становится задачей, alert без действия удаляется | all | growth | medium — шум глушит реакцию на настоящий сбой | ops | config | SRE-MONITORING, MAJORS-ALERTING, GITLAB-DELETING-ALERTS |
| observability.9 | Spending limit или billing alert стоит у каждого платного провайдера — облако, SMS, email | all | launch | high — без лимита счёт облака вырастает в сотни раз незамеченным | ops | dashboard | OWASP-API4-2023, FIREBASE-LAUNCH, VERCEL-PROD-CHECKLIST |
| observability.10 | Один SLO на главное действие пользователя и письменная error budget policy; при малом трафике сигнал даёт synthetic check | all | growth | low — без политики SLO ничего не решает | author | owner, config | SRE-WB-SLO, SRE-SLO-ALERTING |

### incidents

| id | check | applies | stage | severity | owner | how | sources |
|---|---|---|---|---|---|---|---|
| incidents.1 | Три уровня severity инцидента с письменными критериями объявления; при сомнении — высший | all | launch | medium — без критериев инцидент объявляют поздно | author | owner | ATL-SEVERITY, PAGERDUTY-SEVERITY, POSTHOG-INCIDENTS, SRE-INCIDENTS |
| incidents.2 | План реакции записан: кто узнаёт, где ведётся связь, кто откатывает, к кому эскалировать; доступы есть не у одного человека | all | launch | high — у ночной аварии без плана и второго человека нет выхода | author | owner | VERCEL-PROD-CHECKLIST, INCREMENT-ASK-EXPERT, LARSON-INCIDENTS, MERCARI-PRR |
| incidents.3 | Первое действие — остановить ущерб и откатить недавний `deploy`, расследование потом | all | launch | medium — расследование до восстановления удлиняет простой | ops | owner | SRE-INCIDENTS, PAGERDUTY-SEVERITY, ATL-INCIDENT-RESPONSE, INCREMENT-ASK-EXPERT |
| incidents.4 | Status page есть и служит главным каналом сообщений об инцидентах; остальные каналы ведут на неё | all | launch | medium — без неё пользователи узнают об аварии из соцсетей | ops | page | ATL-INCIDENT-COMMS, SAAS-CTO-CHECKLIST, UPPTIME, vendors:upptime, vendors:instatus, vendors:better-stack, vendors:statuspage |
| incidents.5 | Шаблоны сообщений об инциденте написаны заранее; первое сообщение признаёт проблему, даже если деталей нет | all | launch | medium — у маленькой команды нет отдельного человека на коммуникацию | author | owner | ATL-INCIDENT-COMMS, PAGERDUTY-DURING, GITLAB-CMOC |
| incidents.6 | Пока инцидент мешает пользоваться продуктом, обновление выходит не реже раза в час и называет время следующего | all | growth | medium — тишина хуже сообщения «новостей нет» | author | owner | ATL-INCIDENT-COMMS, GITLAB-CMOC |
| incidents.7 | ЕС: об утечке персональных данных регулятор узнаёт не позже 72 часов после обнаружения, пользователи — без задержки при высоком риске | eu | launch | high — сроки GDPR Art. 33 и 34 действуют | author | owner | GDPR, ATL-INCIDENT-COMMS, law:gdpr-breach-notification |
| incidents.8 | Postmortem пишется по триггерам — видимый простой, потеря данных, ручной откат, сбой мониторинга — blameless, в первые дни после разрешения; у каждого действия есть владелец и срок | all | growth | medium — без postmortem тот же инцидент повторяется | author | owner | SRE-POSTMORTEM, SRE-WB-POSTMORTEM, ATL-POSTMORTEM, PAGERDUTY-POSTMORTEM |
| incidents.9 | Инцидент ведётся в одном живом документе или канале с отметками времени | all | growth | low — без журнала postmortem восстанавливает события по памяти | ops | owner | SRE-INCIDENTS, POSTHOG-INCIDENTS, ATL-INCIDENT-RESPONSE |
| incidents.10 | О сбое сообщают публично, даже если его не заметили; после серьёзного инцидента — публичный разбор с извинением | all | growth | low — открытость сохраняет доверие | author | page | GETTING-REAL, ATL-INCIDENT-COMMS, PAGERDUTY-POSTMORTEM |
| incidents.11 | Плановое обслуживание объявляется заранее, подписчики status page получают уведомление | all | growth | low — неожиданный простой выглядит как авария | ops | page | STATUSPAGE-MAINTENANCE |

### backups

| id | check | applies | stage | severity | owner | how | sources |
|---|---|---|---|---|---|---|---|
| backups.1 | Backup автоматический, по правилу 3-2-1: три копии, два носителя, одна вне основного аккаунта или провайдера, одна офлайн или неизменяемая | all | launch | high — без копии вне площадки авария провайдера или ransomware уносит данные | ops | config | BACKBLAZE-321, CISA-RANSOMWARE, GRUNTWORK-PROD-INFRA |
| backups.2 | Restore проверяется автоматически по расписанию на отдельном окружении | all | launch | high — у GitLab в 2017 ни один из пяти механизмов backup не сработал | ops | config | GITLAB-2017-OUTAGE, AWS-DR-OPTIONS, CISA-RANSOMWARE, SAAS-CTO-CHECKLIST, MTDVIO-SERVERSIDE |
| backups.3 | У сохранности данных есть названный владелец | all | launch | medium — без владельца restore никто не проверяет | author | owner | GITLAB-2017-OUTAGE |
| backups.4 | Ошибка backup поднимает alert в канал, который читают | all | launch | high — тихо падающий backup обнаруживают только при потере данных | ops | config | GITLAB-2017-OUTAGE, POSTGRES-PITR |
| backups.5 | Point-in-time recovery для основной БД: base backup и непрерывный архив WAL, архивация проверена до первого base backup | all | launch | medium — откат на минуты назад после ошибочной миграции возможен только так | ops | config | POSTGRES-PITR, MERCARI-PRR |
| backups.6 | Backup включает код, конфигурацию и infrastructure as code; реплика за backup не считается | all | launch | medium — без конфигурации восстановление превышает RTO, а реплика повторяет порчу данных | ops | config | AWS-DR-OPTIONS |
| backups.7 | RPO и RTO записаны как решение бизнеса, стратегия DR выбрана по стоимости | all | growth | low — без решения стратегия DR выбирается случайно | author | owner | AWS-DR-BCP, AWS-DR-OPTIONS |
| backups.8 | Break-glass доступ не зависит от основной системы входа, хранится в vault и проверяется | all | growth | medium — когда основной вход сломан, обычный доступ тоже недоступен | author | owner | AWS-BREAK-GLASS |
| backups.9 | Домен закрыт статусами `clientTransferProhibited` и `clientDeleteProhibited` | all | launch | medium — угнанный или удалённый домен останавливает продукт и почту | ops | dashboard | ICANN-EPP |
| backups.10 | Данные production не восстанавливаются и не копируются в non-production окружения | all | launch | medium — копия в тестовом окружении — утечка без защиты production | ops | owner | SAAS-CTO-CHECKLIST |

### release

| id | check | applies | stage | severity | owner | how | sources |
|---|---|---|---|---|---|---|---|
| release.1 | `deploy` автоматический и повторяемый, откат записан и выполняется одной командой | all | launch | high — без отката ошибка релиза держит продукт сломанным | ops | config, owner | GRUNTWORK-CHECKLIST, MERCARI-PRR, VERCEL-PROD-CHECKLIST, SRE-WB-CANARY |
| release.2 | Окружения dev, test и production разделены | all | foundation | medium — общее окружение позже разделяется с переносом данных и конфигурации | ops | config | FIREBASE-LAUNCH |
| release.3 | Миграции БД идут по схеме expand/contract, contract — отдельным релизом | all | foundation | medium — пока contract не сделан, откат кода безопасен | backend | code | FOWLER-PARALLEL-CHANGE |
| release.4 | Мобильное приложение читает remote `minimum_version`: ниже минимума — неотключаемый экран обновления, безопасный default в бандле, версии сравниваются числами | mobile | foundation | medium — механизм работает только в версиях, которые его уже содержат | client | code | FIREBASE-MIN-VERSION, AND-INAPP-UPDATES |
| release.5 | Клиент в браузере версионирует assets, чтобы старая вкладка не ломалась о новый API | all | launch | medium — старый клиент молча падает после несовместимого изменения | client | code, config | MTDVIO-SPA, FIREBASE-LAUNCH |
| release.6 | Свои страницы 404, 500 и maintenance | all | launch | low — стандартная страница сервера пугает и не ведёт назад | client | page | MTDVIO-SPA, FRONTEND-CHECKLIST, WEBSITE-LAUNCH-CHECKLIST, SHOPIFY-APP-REQS |
| release.7 | Kill switch есть у каждой некритичной функции и внешней интеграции | all | growth | medium — без него деградация требует `deploy` | backend | code | FOWLER-FEATURE-TOGGLES, LD-KILL-SWITCH |
| release.8 | У release flag есть дата удаления | all | growth | low — забытые флаги копятся как долг | backend | code | FOWLER-FEATURE-TOGGLES |
| release.9 | Change fail rate и время восстановления после неудачного `deploy` считаются | all | growth | low — без метрик не видно, становятся ли релизы безопаснее | ops | dashboard | DORA-METRICS |
| release.10 | Поддерживаемые браузеры определены и записаны | all | launch | low — без списка непонятно, что тестировать и на что отвечать поддержке | author | owner | SAAS-CTO-CHECKLIST |
| release.11 | Дата запуска — не пятница и не канун праздника, внешние события учтены | all | launch | low — авария в выходные встречает команду без людей | author | owner | SRE-LAUNCH-CHECKLIST |
| release.12 | Вывод продукта или функции из эксплуатации описан: данные, уведомление пользователей, отзыв выданных токенов | all | growth | low — закрытие без плана оставляет данные и токены живыми | author | owner | GOVUK-LIVE, SLACK-MARKETPLACE |

### admin

| id | check | applies | stage | severity | owner | how | sources |
|---|---|---|---|---|---|---|---|
| admin.1 | Интерфейс admin есть с первого дня, поддержка не ходит в БД production внешним клиентом | accounts | launch | medium — внешний клиент к БД production даёт права на запись без журнала | backend | code | SAAS-CTO-CHECKLIST, AWS-SAAS-LENS |
| admin.2 | Admin находит пользователя по email или id и показывает его состояние (толкование, не цитата: канонического списка функций admin первоисточник не даёт) | accounts | launch | medium — без поиска поддержка не находит, о ком обращение | author | code | SAAS-CTO-CHECKLIST |
| admin.3 | Admin показывает план, платежи и историю подписки пользователя (толкование, не цитата) | paid+accounts | launch | medium — без них обращение об оплате разбирается в консоли процессора | author | code | SAAS-CTO-CHECKLIST, STRIPE-DISPUTES |
| admin.4 | Возврат делается из admin, без захода в консоль процессора (толкование, не цитата: быстрый возврат снижает число disputes) | paid+accounts | growth | low — возврат через консоль медленнее и без журнала продукта | author | code | STRIPE-DISPUTES, GP-REFUNDS |
| admin.5 | Impersonation пользователя доступна администраторам, и каждая сессия impersonation пишется в audit log | accounts | launch | medium — без неё поддержка воспроизводит жалобу вслепую | backend | code | SAAS-CTO-CHECKLIST, GITLAB-ADMIN-IMPERSONATION |
| admin.6 | Действия администраторов и изменения записей пишутся в audit log на уровне БД | accounts | foundation | medium — журнал изменений закладывается в схему | backend | code | SAAS-CTO-CHECKLIST, GRUNTWORK-CHECKLIST, OWASP-TOP10-2025 |
| admin.7 | Раздел admin закрыт отдельной авторизацией | accounts | launch | high — открытый раздел admin отдаёт все аккаунты | backend | code, config | WEBSITE-LAUNCH-CHECKLIST, GRUNTWORK-CHECKLIST |
| admin.8 | Доступ read-only к SQL для администраторов внутри приложения | accounts | growth | low — снимает запросы к БД внешним клиентом | backend | code | SAAS-CTO-CHECKLIST |
| admin.9 | Deep links ведут на конкретные состояния продукта, и поддержка ими пользуется | all | growth | low — ссылка короче инструкции из пяти шагов | client | code | SAAS-CTO-CHECKLIST |
| admin.10 | B2B: операционные представления знают tenant — нагрузка, ошибки и стоимость видны по клиенту | business | growth | low — без этого проблему одного клиента не отличить от общей | backend | dashboard | AWS-SAAS-LENS |

### analytics

| id | check | applies | stage | severity | owner | how | sources |
|---|---|---|---|---|---|---|---|
| analytics.1 | Ключевые события воронки — визит, регистрация, первое использование, возврат — определены до запуска | all | launch | medium — без baseline запуск нечем оценить | author | owner | GRUNTWORK-CHECKLIST, MTDVIO-SPA, IH-SAAS-LAUNCH |
| analytics.2 | Tracking plan — один источник истины: какие события, где они в коде и зачем нужны бизнесу | all | launch | low — без плана события расходятся между клиентами | author | owner | SEGMENT-TRACKING-PLAN |
| analytics.3 | Соглашение об именах событий выбрано и держится; имена событий и свойств — фиксированные строки, не собираются динамически | all | foundation | medium — переименование событий позже рвёт историю | client | code | POSTHOG-ANALYTICS-BP, SEGMENT-TRACKING-PLAN |
| analytics.4 | Ключевые события отправляет backend | all | launch | medium — события backend надёжнее событий клиента | backend | code | POSTHOG-ANALYTICS-BP |
| analytics.5 | `identify()` вызывается при входе, и события до входа связываются с пользователем | accounts | launch | medium — иначе воронка до регистрации обрывается | client | code | POSTHOG-ANALYTICS-BP |
| analytics.6 | Событий мало, контекст в свойствах; на каждое значение свойства своё событие не заводится | all | growth | low — лишние события размывают отчёты | client | code | SEGMENT-TRACKING-PLAN |
