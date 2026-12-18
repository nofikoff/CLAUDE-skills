# Mobile app patterns

Что известно о первом запуске, входе, paywall, уведомлениях, возврате пользователей и жалобах — с числами и источниками. Пункты аудита из этого не выводятся: их держит [checklist.md](checklist.md). Правила магазинов для экрана подписки и удаления аккаунта — [store.md](store.md). Доменное — [domains/](domains/).

Идентификатор в квадратных скобках — источник из [sources.md](sources.md). `B-NN` — строка [Industry benchmarks](#industry-benchmarks): отраслевые числа меняются каждый год, поэтому живут только там, со сроком перепроверки по [contract.md §Freshness](contract.md#freshness). Факт с истёкшим `recheck_after` не выдаётся автору без перепроверки.

## Launch and splash

Источники разводят три вещи, которые в разговоре смешивают:

1. **Launch screen** — системный экран запуска, обязателен на iOS и на Android 12+. Рассказа на нём нет. Apple: «A launch screen isn't part of an onboarding experience or a splash screen, and it isn't an opportunity for artistic expression» и «The launch screen isn't a branding opportunity» [HIG-LAUNCH]. Android показывает иконку на одном цвете; «the design guidelines recommend against using a branding image» [AND-SPLASH].
2. **Splash screen** — брендовая картинка. Допустима коротко: Apple с 2024 года ставит её в начало onboarding, «just long enough for people to absorb the information at a glance» [HIG-ONBOARD]. Google 2015: «never keep the user waiting» [GGL-APPUX]. Для игр Apple советует обходиться без неё [APPLE-GAMES].
3. **Карусель-рассказ** (deck-of-cards, Top User Benefits). NN/g: «we don't recommend deck-of-cards onboarding» и «avoid creating app onboarding whenever possible» [NNG-ONBOARD].

Вывод исследования 2026-11-29: гипотеза «для мобильного приложения важен стартовый экран-рассказ» источниками не подтверждается. Числа против карусели:

- Единственное найденное контролируемое исследование — 70 участников, 4 приложения, по 35 в группе. Туториал не поднял успешность (91 % у читавших против 94 % у пропустивших) и не ускорил работу (93,49 с против 85,17 с, p > 0,1). Приложение показалось сложнее: SEQ 4,92 против 5,49, p = 0,047 [NNG-TUTORIALS].
- Fabulous убрал два шага onboarding: «a 7% improvement in the rate of users completing the onboarding flow», удержание не изменилось (2017) [GGL-FABULOUS].
- Качественные тесты Smashing (2014): пользователи пропускают туры и оверлеи — «I just want to get in the app and start exploring» [SM-2014].
- Цифр, показывающих рост удержания или конверсии от карусели, исследование не нашло. Цифра «60–80 % users skip» встречалась без источника.

Если карусель всё же нужна: не больше трёх слайдов о пользе, Skip и «Начать» на каждом, только первый запуск [M2-ONBOARD]. Её запускают A/B-тестом против варианта без неё. Карусель, которая не выигрывает, убирают: «if the flow isn't working, kill it!» [GGL-APPUX].

Материал 2 разрешает Top User Benefits, когда продукт решает новую задачу. Источник помечен «Material 2 is no longer maintained», и в прочитанных страницах Material 3 замены этой модели нет [M2-ONBOARD].

## Onboarding

- **Длина в разных выборках расходится на порядок.** Adapty считает медиану 5 экранов, а Mobbin — среднее 25 (B-01, B-02). Mobbin считает каждый экран урока и опроса, поэтому числа сравнивают только внутри одного метода.
- **Потеря на первом экране** — 10,2 % сессий onboarding, в пять раз больше, чем на любом следующем (B-03). Onboarding заканчивают 9 из 10 начавших (B-03).
- **Длинный и персонализированный onboarding в кейсах Adapty выигрывал** (B-04). Приложения не названы, это кейсы вендора, и они противоречат NN/g: там измерялась успешность задачи, здесь — оплата.
- **Цель вместо списка функций.** ASL Bloom перевёл onboarding на пользу и устремления, а paywall — в «bridge to achieving user goals» и разбил его на два экрана. Результат: trial conversion +15 %, ARPU +12 %, 30-day retention +18 %, абсолютных значений нет [RC-ASLBLOOM].
- **Отложенная настройка.** «Postpone nonessential setup flows or customization steps. Provide reasonable default settings» [HIG-ONBOARD].
- **Ценность до paywall** RevenueCat считает подходящей для категорий, где сам предмет привлекает: «works best for health, nutrition, and education apps where the subject matter itself is the draw» [RC-VALUE].

## Sign-in

- **Duolingo перенёс экран входа на несколько шагов**: «Simply moving the sign-up screen back a few steps led to about a 20% increase in DAUs». Мягкие и жёсткие стены вместе дали +8,2 % DAU; без мягких стен жёсткие «perform significantly worse». Кнопка отказа «Discard my progress», заменённая на «Later», «moved the needle» [DUO-FRR].
- **Момент входа** у Duolingo — после урока: «Signup prompts occur at logical moments in the user journey—after users complete a language lesson» [APPCUES-DUO].
- **Apple**: «Delay sign-in for as long as possible. People often abandon apps when they're forced to sign in before they can do anything useful» [HIG-ACCOUNTS]. NN/g (2014): «Users are utterly vexed to have to enter information before they get a taste of what is in store for them» [NNG-LOGINWALL].
- **Вендор onboarding-инструментов**: «Sign-ups are friction. Let users experience your app first, then ask them to commit» [ADAPTY-FIX]. При этом вход в onboarding спрашивают 48 % приложений (B-03).
- **Обратная сторона отложенного входа** — email не собирается. Первоисточник не открыт: UNVERIFIED.

## Paywall

Правила магазинов для экрана подписки — [store.md](store.md) (`AS-SUBS-SCREEN`, `AS-3.1.2`, `GP-SUBS-DISCLOSURE`, `GP-SUBS-CANCEL`).

- **Место.** Phil Carter: «paywalling new users immediately after they understand the product's core value proposition» [RC-2026]. Jake Mor: «The most important thing is getting a user to an aha moment as quickly as possible» и «Usually, the winning combination on every app is on every app open, before using any locked feature» [RC-PLACEMENT]. 14 из 20 топ-приложений показывают первый paywall после последнего экрана onboarding (B-05).
- **Trial начинают в день установки**, кроме Education, где заметная доля начинается через месяц и позже (B-06).
- **Hard paywall против freemium**: конверсия в пять раз выше, удержание через год почти то же, возвратов больше (B-07). «Hard paywalls don't create stickier users despite filtering for higher intent» [RC-2026].
- **Paywall в onboarding против мягкого** и доля приложений с paywall в onboarding — B-08.
- **Длина trial**: длинные конвертируют лучше, а у 3-дневных больше половины отмен в день 0 (B-09).
- **Удержание по длительности плана и окно оттока годовых** — B-10.
- **Противоречие внутри State of Subscription Apps 2026**: «Half of all conversions happen on Day 0» (медиана 50,6 %) и в другом блоке «1/3 of all conversions happen on day zero for both methods» [RC-2026]. Какую цифру брать, источник не решает.

## Notifications

- **Android 13+**: «your app's notifications are off by default»; при `targetSdk` ≥ 33 «your app has complete control over when the permission dialog is displayed» [AND-NOTIF].
- **Когда спрашивать.** Google: «Before you ask users to grant any permissions, let them familiarize themselves with your app» и «you might wait until the third or fourth time the user launches your app»; запрос — «in the correct context, so that it's explicitly clear what the notifications are used for» [AND-NOTIF]. Apple допускает запрос внутри onboarding, если функция без разрешения не работает, иначе — при первом обращении к функции [HIG-ONBOARD].
- **Видимость объёма**: «Users can see the number of daily notifications that your app sends» [AND-NOTIF].
- **Opt-in и эффект soft prompt** — B-11, B-12. Старые вендорские кейсы soft ask: NHL «saw a 36% increase» (2016) [AIRSHIP-OPTIN]; Cluster — 100 % согласия на системный запрос после «Notify Me.» (около 2014, дата по путям картинок) [CHEN-PUSH].
- **Напоминания внутри onboarding** — B-13.

## Retention mechanics

Числа ниже — кейсы одной компании, Duolingo, в относительных величинах.

- **Удержание текущих пользователей (CURR)** — главный рычаг: «we were able to increase CURR by 21%… a reduction in the daily churn of our best users by over 40%»; итог — «helped us grow DAU by 4.5x over four years». Автор сам оговаривает, что корреляция серии с удержанием может быть selection bias [DUO-LENNY].
- **Серия (streak)**. Отделение серии от дневной цели: «a 3.3% increase in Day 14 retention», «a 1% increase in our overall daily active learners» [DUO-STREAK2]. Ученики с серией ≥ 7 дней «are 3.6 times more likely to complete their course»; два freeze одновременно — +0,38 % дневных активных; анимация вехи — +1,7 % к доле новых, оставшихся через 7 дней [DUO-STREAK].
- **Weekend Amulet** (защита серии на выходные): «retention went up 2.1% and 4% D7 and D14» [DUO-FRR].
- **Напоминания.** Объём ограничен: «they could not increase the quantity of notifications without strong justification and CEO approval» [DUO-LENNY]. Интервал — «23.5 hours»; победивший текст сам по себе дал «a 5% increase in DAUs» [DUO-FRR]. Шаблон выбирает bandit-алгоритм и понижает недавно показанные; анализ шёл по «~200 million practice reminders sent over a 34-day period» [DUO-BANDIT]. Правило «перестаём слать после N игнорирований» в первоисточнике не найдено: UNVERIFIED.
- **Widget на домашнем экране**: «the widget was just as effective as Duo's iconic push notifications», с контролем на то, что виджет ставят более мотивированные [DUO-WIDGET]. Виджету не нужно разрешение на уведомления.
- **Leaderboards**: «Overall learning time increased by 17%» [DUO-LENNY]. Критика — ниже.

Критика механик:

- Gina Gotthilf: «Streaks make people come back more, but losing a streak is also a big reason why people quit» [GD-DUO].
- Silverman и Barasch, 7 исследований: сохранённая серия повышает дальнейшее вовлечение относительно прерванной; эффект «attenuated when consumers can "repair" a broken streak» [SILVERMAN-2023]. Barasch о сообщениях после срыва: «We found that kind of messaging typically doesn't work» [CU-BARASCH].
- Злоупотребление геймификацией (анализ форумов и 15 интервью): о лигах — «one of the cheapest ways to rack up XP if you want to cheat your way to the top» [MOGAVI-2022].
- Платный ремонт серии занесён в каталог deceptive.design [DECEPTIVE-DUO]. Каталог оговаривает, что его примеры не установленный факт нарушения.

## Rating prompt

- Apple: «Avoid asking for a rating on first launch or during onboarding», «Consider allowing at least a week or two between requests», «The system automatically limits the display of the prompt to three occurrences per app within a 365-day period» [HIG-RATINGS]. Правило 5.6.1 запрещает свои окна оценки [ASRG].
- Google: «Trigger the in-app review flow after a user has experienced enough of your app»; нельзя спрашивать до карточки или во время неё, «including questions about their opinion (such as "Do you like the app?")»; квота закрыта, и «you should not have a call-to-action option (such as a button) to trigger the API» [AND-REVIEW].
- Ответ на отзыв повышает шанс, что автор поднимет оценку, до шести раз: 4,4 % отзывов с ответом против 0,7 % без ответа (2018, 4,5 млн отзывов, 2 328 приложений) [HASSAN-EMSE-2018].

## Cancellation and honesty

- **Жалобы на Duolingo в BBB** — 253 за три года, 76 за 12 месяцев (на 2026-11-29); главная тема — trial, ставший списанием без обещанного напоминания: «The app promised a reminder before I would be charged over $120» [BBB-DUO]. Это непроверенные заявления пользователей.
- **Trial со списанием сразу**: «immediately after approving the trial, a one-time charge of $35 was taken» [SIKAYETVAR].
- **Apple**: «always make it easy for people to access the system-provided management UI where they can cancel if they wish»; после отмены допустимо предложение вернуться, есть win-back offers [APPLE-SUBS].
- **Google Play** напоминает о конце trial письмом сам (2020): «We now email users a reminder before their free trial or intro price ends» [AND-BLOG-2020-SUBS]. Действует ли это сейчас — не проверено. С 2026-09-29 у Play есть Winback и Retention Offers в потоке отмены, часть — через Early Access Program [AND-BLOG-2026-SUBS].
- **Кого реально вернуть** — B-14.
- **Право США.** Правило FTC «click-to-cancel» отменено 8-м округом 2025-07-08 по процедурным основаниям; действуют правило 1973 года, Section 5 FTC Act и законы штатов «such as California, New York, and Vermont» [DLA-FTC]. Подписка через магазин отменяется в магазине, поэтому для приложения важнее правила магазинов.

## Complaints

- **Таксономия Khalid et al.** — 6 390 отзывов 1–2★ к 20 бесплатным iOS-приложениям, июнь 2012 [KHALID-2015]. Частые жалобы — функциональная ошибка, запрос функции, вылет — дают больше 50 % всех. Сильнее всего по рейтингу бьют редкие: «'Privacy and Ethical', 'Hidden Cost' and 'Feature Removal' are the top three most negatively-perceived complaints». Около 11 % отзывов говорят, что обновление сломало работавшее.

  | Тип | Медиана доли, % | Ранг влияния | 1★:2★ |
  |---|---|---|---|
  | Functional Error | 26,68 | 7 | 2,1 |
  | Feature Request | 15,13 | 12 | 1,28 |
  | App Crashing | 10,51 | 4 | 2,85 |
  | Network Problem | 7,39 | 6 | 2,25 |
  | Feature Removal | 2,73 | 3 | 4,23 |
  | Hidden Cost | 1,54 | 2 | 5,63 |
  | Privacy and Ethical | 1,19 | 1 | 8,56 |

- **Плохие обновления** — 250 худших из 26 726 обновлений 2 526 приложений Google Play: «feature removal and UI issues have the highest increase in the percentage of negative reviews», медианные коэффициенты 3,5 и 3,4. За 3,5 стоят обязательная регистрация, появившаяся в обновлении, и просьбы убрать уведомления; пользователи просят «revert back to the old user interface» [HASSAN-TSE-2020].
- **Реклама** — 18 302 отзыва: «most of the ad reviews complain about the number of ads (45.51%) and display frequency (25.02%)» [GAO-2020].
- **Dark patterns**: «95% of apps contain one or more forms of DPs» (240 приложений); nagging — у 55 %; 55 % из 589 опрошенных их не заметили [DIGERONIMO-2020]. Обзор FTC, ICPEN и GPEN 2024 — B-15. Десять категорий нечестности, среди них «unfair cancellation and refund policies» и «delusive subscriptions» [OBIE-2022].
- **Стабильность**: «half of the 1-star reviews mentioned app stability» (2017); Busuu поднял рейтинг с 4,1 до 4,5, занявшись производительностью [AND-BLOG-2017]. Порог 8 % на модель введён в 2022 году, с ним «we've seen a stronger correlation with uninstalls» без чисел [AND-BLOG-2022].

## Uninstall and ratings

- Причины удаления, окно решения и влияние рейтинга на установку — B-16 … B-20. Опросы разные по выборке и году, поэтому их не суммируют.

## Anti-patterns

Общие для любых приложений; доменные — в [domains/learning.md](domains/learning.md#anti-patterns). Источник каждого — в разделах выше и в `REVIEWS-SAMPLE` [REVIEWS-SAMPLE].

1. **Уведомления-упрёки и давление серией.** Пост о планшете умершего отца, которому приложение пишет «you're scaring me!», — 474 очка на r/duolingo [REDDIT-DUO-DECEASED].
2. **Платная заморозка серии и её списание без спроса** [DECEPTIVE-DUO].
3. **Реклама и upsell посреди действия, перекрывающие экран** [GAO-2020].
4. **Рекламная вкладка в tab bar вместо пользовательской**: «make room for 2 worthless icons» [REDDIT-DUO-NAGWARE].
5. **Запрос оценки в момент разочарования или после каждого действия** [AND-REVIEW, HIG-RATINGS].
6. **Редизайн без пути назад и удаление функций** [HASSAN-TSE-2020].
7. **Экран объявления, который не закрывается.**
8. **Подписка мимо магазина, автопродление без напоминания, отмена без кнопки** [OBIE-2022].
9. **Trial, который списывает сразу или не напоминает, хотя обещал** [BBB-DUO, SIKAYETVAR].
10. **Обязательное согласие на передачу данных третьим лицам ради базовой функции** — privacy первая по влиянию на рейтинг [KHALID-2015].
11. **Потеря прогресса при синхронизации или переустановке.**
12. **Покупка, не привязанная к аккаунту**: после удаления аккаунта «Restore Purchase» не работает.
13. **Нестабильность** — половина отзывов 1★ про стабильность (2017) [AND-BLOG-2017].

## Industry benchmarks

| id | fact | sources | checked | recheck_after |
|---|---|---|---|---|
| B-01 | Медиана onboarding — 5 экранов, у каждого десятого 20 и больше; Health & Fitness — 12, Education — 9, Utilities и Productivity — 4; данные 2025-11 … 2026-10 | ADAPTY-ONB | 2026-11-29 | 2027-11-29 |
| B-02 | Среднее onboarding — 25 экранов, диапазон 3–187, медиана Education — 25, у Duolingo 76; выборка 1 460 потоков, paywall в onboarding — у 217 из 986 приложений, у Education front-loaded paywall — 45,9 % | MOBBIN-ONB | 2026-11-29 | 2027-11-29 |
| B-03 | 10,2 % сессий onboarding кончаются на первом экране, в пять раз больше, чем на любом следующем; onboarding заканчивают 9 из 10; 48 % просят зарегистрироваться в onboarding; 39 % готовят запрос уведомлений промежуточным экраном | ADAPTY-ONB | 2026-11-29 | 2027-11-29 |
| B-04 | Длинный onboarding против его отсутствия (Entertainment): +40 % оплат на iOS и +20 % ARPU; сокращение затем дало −13 % конверсии. Персонализированный против общего (Productivity): +8,5 % trial, +17 % платящих | ADAPTY-FIX | 2026-11-29 | 2027-11-29 |
| B-05 | 14 из 20 проверенных топ-приложений показывают первый paywall после последнего экрана onboarding | ADAPTY-ONB | 2026-11-29 | 2027-11-29 |
| B-06 | 82 % trial начинаются в день установки (данные 2024); в 2026 «Nearly all trial starts happen on Day 0». Education — наименьшая доля trial в день 0, 78,5 %, и наименьшая платная конверсия в день 0, 28,5 %; по Adapty в Education в день установки начинается 71,3 % trial, а 23,5 % — через 31 день и позже | RC-2025, RC-2026, ADAPTY-EDU | 2026-11-29 | 2027-11-29 |
| B-07 | Hard paywall конвертирует в пять раз лучше freemium (10,7 % против 2,1 %), удержание через год почти то же (2026); в 2025 медиана 12,11 % против 2,18 %, возвраты 5,8 % против 3,4 % | RC-2026, RC-2025 | 2026-11-29 | 2027-11-29 |
| B-08 | Paywall в onboarding с trial конвертирует в среднем 1,78 %; мягкие paywall — примерно на 50 % лучше, но приводят менее ценных пользователей | ADAPTY-EDU | 2026-11-29 | 2027-11-29 |
| B-09 | Trial 17+ дней конвертирует на 70 % лучше коротких (42,5 % против 25,5 %), 5–9 дней — 37,4 %; 55 % отмен 3-дневных trial — в день 0; доля trial до 4 дней выросла до 46,5 % (2026). В 2025 у trial 17–32 дня медиана 45,7 % | RC-2026, RC-2025 | 2026-11-29 | 2027-11-29 |
| B-10 | Годовые планы продлеваются в 83,4 % случаев, месячные — 39,2 %, недельные — 18,7 %; первый месяц даёт 35 % отмен годовых (2026); в 2025 почти 30 % годовых отменялись в первый месяц. Install → paid (D35) — медиана 2,0 % | RC-2026, RC-2025 | 2026-11-29 | 2027-11-29 |
| B-11 | Opt-in уведомлений на Android за год упал с 85 % до 67 %, на iOS — с 58 % до 56 % (данные 2024-07 … 2025-07); в 2026 Airship говорит о почти равных долях на двух платформах | BATCH-PUSH, AIRSHIP-2026 | 2026-11-29 | 2027-11-29 |
| B-12 | Onboarding-кампании поднимают opt-in до 40 % выше среднего по категории; in-app сообщения дают в среднем +14 % opt-in среди отказавшихся; совет — «soft prompt» перед системным диалогом | AIRSHIP-2025 | 2026-11-29 | 2027-11-29 |
| B-13 | Настройка напоминаний внутри onboarding против домашнего экрана (неназванное Education-приложение): +6,4 % trial, +24 % ARPU | ADAPTY-FIX | 2026-11-29 | 2027-11-29 |
| B-14 | Отписавшиеся месячные подписчики возвращаются в 20 % случаев, недельные — в 9 %, годовые — в 5 % | RC-2026 | 2026-11-29 | 2027-11-29 |
| B-15 | 76 % из 642 проверенных сайтов и приложений с подписками используют хотя бы один возможный dark pattern (2024-07-10) | FTC-2024 | 2026-11-29 | 2027-11-29 |
| B-16 | Причины удаления (2023, 11 000+ взрослых, 10 стран): освободить память 32 %, слишком много рекламы 30 %, не пользовался 26 %, не оправдало ожиданий 25 %, запутанное, сломанное или медленное 19 %, слишком много уведомлений 18 %, «Overly aggressive pay walls» 11 %; 73 % решают судьбу приложения в первые одну-две недели, 57 % — после одного-двух использований | AIRSHIP-2023-SURVEY | 2026-11-29 | 2027-11-29 |
| B-17 | Больше не пользуюсь 39 %, реклама и уведомления 28 %, память 20 %, технические проблемы 11 % (2 000+ пользователей, пост 2019, обновлён 2025-01-30); заголовки поста противоречат тексту | CLEVERTAP-UNINSTALL | 2026-11-29 | 2027-11-29 |
| B-18 | 38 % оставляют приложение именно потому, что оно шлёт мало уведомлений; 54 % удаляют приложение, когда оно больше не нужно; 77 % оставляют приложение, ставшее частью рутины; размер выборки не назван | CLUTCH-2026 | 2026-11-29 | 2027-11-29 |
| B-19 | Удаление Android-приложений за 30 дней — 46,9 % в 2023 и 46,1 % в 2024, большая часть — в первый день | APPSFLYER-2025 | 2026-11-29 | 2027-11-29 |
| B-20 | Скачать приложение с рейтингом 2★ готовы 15 % потребителей, 3★ — 50 %, 4★ — 96 % (2015); переход с 3★ на 4★ даёт до +89 % конверсии страницы, средний рейтинг 1 000 приложений — iOS 4,53, Android 4,05 (2021) | APPTENTIVE-2015, ALCHEMER-2021 | 2026-11-29 | 2027-11-29 |
