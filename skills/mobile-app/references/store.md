# Store requirements

Требования Google Play и App Store к сборке, аккаунту, подпискам и удалению аккаунта. Каждая строка несёт `checked` — дату чтения первоисточника — и `recheck_after` по [contract.md §Freshness](contract.md#freshness). Режим `store` выдаёт строку с истёкшим `recheck_after` только после перепроверки ([modes/store.md](modes/store.md)). Источники — [sources.md](sources.md).

## Google Play

| id | requirement | applies | deadline | sources | checked | recheck_after |
|---|---|---|---|---|---|---|
| GP-TARGET-API | Новые приложения и обновления таргетят Android 16 (API 36); extension — до 2026-11-01. Приложение без API 35+ не видно новым пользователям на более новых Android. Требование к API 37 ещё не объявлено | сборка | 2026-08-31 | GP-TARGET | 2026-11-29 | 2027-05-29 |
| GP-16KB | Приложения с target 35+ поддерживают страницы памяти 16 KB; обновление без поддержки 16 KB не выпустить. AGP 8.5.1+ и NDK r28+ дают совместимость по умолчанию; проверка — `bundletool dump config --bundle=<aab> \| grep alignment` (`PAGE_ALIGNMENT_16K`) или `zipalign -c -P 16 -v 4` | сборка | 2027-02-01 | AND-PAGESIZE | 2026-11-29 | 2027-02-01 |
| GP-EDGE-TO-EDGE | При target 36 на Android 16 отказаться от edge-to-edge нельзя: `windowOptOutEdgeToEdgeEnforcement` выключен; в Expo Router `statusBarTranslucent` и `navigationBarTranslucent` устарели | сборка | — | AND-16, EXPO-CONFIG | 2026-11-29 | 2027-05-29 |
| GP-PREDICTIVE-BACK | При target 36 на Android 16 системные анимации predictive back включены, `onBackPressed` не вызывается, `KEYCODE_BACK` не приходит; временный opt-out — `android:enableOnBackInvokedCallback="false"`. В Expo `android.predictiveBackGestureEnabled` по умолчанию `false` | сборка | — | AND-16, EXPO-CONFIG | 2026-11-29 | 2027-05-29 |
| GP-LARGE-SCREEN | При target 36 на экранах sw600dp+ фиксация ориентации и запрет изменения размера игнорируются; opt-out `PROPERTY_COMPAT_ALLOW_RESTRICTED_RESIZABILITY` временный и пропадёт при target 37 | сборка | — | AND-16 | 2026-11-29 | 2027-05-29 |
| GP-CLOSED-TEST | Личный аккаунт разработчика, созданный после 2023-11-13, перед production проходит closed test: не меньше 12 тестеров, подписанных 14 дней подряд; выход и повторная подписка запускают отсчёт заново | аккаунт | — | GP-CLOSED-TEST | 2026-11-29 | 2027-05-29 |
| GP-DEV-VERIFY | Приложения Play регистрируются для Android developer verification «or risk global removal»; с 2026-09-30 защита действует для установок в Бразилии, Индонезии, Сингапуре и Таиланде, глобально — в 2027; 99 % приложений Play регистрирует автоматически | аккаунт | 2026-09-30 | AND-DEVVERIFY, GP-DEADLINES | 2026-11-29 | 2027-05-29 |
| GP-PAYMENTS-PROFILE | Для продажи платных приложений и покупок внутри приложения нужен профиль в Google payments center; созданный из Play Console профиль привязывается к ней сам. Привязка одна и навсегда: чтобы сменить профиль, нужен новый аккаунт разработчика, новый регистрационный взнос и перенос приложений. Страну бизнеса потом не изменить, банковский счёт — в той же стране, адрес — физический, не PO box; страна должна быть в списке поддерживаемых для merchant | аккаунт | — | GP-PAYMENTS-LINK, GP-PAYMENTS-CREATE | 2026-12-29 | 2027-06-29 |
| GP-PBL | Новые приложения и обновления используют Play Billing Library 8+ (PBL 7 — до 2026-11-01 по extension); PBL 8 действует до 2027-08-31, PBL 9 — до 2028-08-31. Последняя — 9.1.0 от 2026-06-18 | billing | 2026-08-31 | GP-PBL-DEPR, GP-PBL-NOTES | 2026-11-29 | 2027-05-29 |
| GP-ACK | Покупка подтверждается (acknowledge) в течение трёх дней, иначе Google вернёт деньги | billing | — | GP-BILLING-INTEGRATE | 2026-11-29 | 2027-05-29 |
| GP-RTDN | Real-time developer notifications приходят через Cloud Pub/Sub от `google-play-developer-notifications@system.gserviceaccount.com` и сообщают только смену статуса; полное состояние — `purchases.subscriptionsv2.get`; Play Developer API требует права «View financial data» | billing | — | GP-BILLING-READY | 2026-11-29 | 2027-05-29 |
| GP-ACCOUNT-ID | `setObfuscatedAccountId` — до 64 символов и без PII в открытом виде, иначе покупки блокируются; значение возвращается в `Purchase` | billing | — | GP-BILLING-PARAMS | 2026-11-29 | 2027-05-29 |
| GP-SUBS-DISCLOSURE | Условия подписки раскрыты: цена, частота списания, автопродление; для trial — как и когда он станет платным и как отменить. Запрещено: годовая подписка, цена которой показана главным образом помесячно, и месячная, не сообщающая об автопродлении | подписки | — | GP-SUBS | 2026-11-29 | 2027-05-29 |
| GP-SUBS-CANCEL | Приложение раскрывает, как управлять подпиской и отменить её, и даёт доступ к простому онлайн-способу отмены; отмена действует с конца оплаченного периода | подписки | — | GP-SUBS | 2026-11-29 | 2027-05-29 |
| GP-SUBS-ELIGIBILITY | Подписки со скидкой по признаку (например, студенческие) раскрывают условия скидки | подписки | 2027-01-27 | GP-DEADLINES | 2026-11-29 | 2027-01-27 |
| GP-FEES | Комиссия за auto-renewing подписки — 15 % при участии в 15%-tier; в Австралии, EEA, Японии, UK и US — «10% + 5% billing fee». Таблица на странице разбита, разбор частично исследования | подписки | — | GP-FEES | 2026-11-29 | 2027-05-29 |
| GP-ACCOUNT-DELETION | Приложение с созданием аккаунта даёт путь удаления в приложении и веб-ссылку, где можно запросить удаление аккаунта и данных; ссылка вписывается в Data safety; данные аккаунта удаляются, удержание части (fraud, безопасность, закон) объявляется пользователю | аккаунт | — | GP-DELETION | 2026-11-29 | 2027-05-29 |
| GP-DATA-SAFETY | Форма Data safety обязательна; каждый SDK, собирающий данные, добавляет в неё строки | листинг | — | GP-DELETION | 2026-11-29 | 2027-05-29 |
| GP-EXACT-ALARM | `SCHEDULE_EXACT_ALARM` на Android 14 по умолчанию запрещён для новых установок; `USE_EXACT_ALARM` — только календарям и будильникам; для действий «примерно в это время» — inexact alarms с окном от 10 минут | сборка | — | AND-EXACT-ALARM | 2026-11-29 | 2027-05-29 |
| GP-LOCAL-NETWORK | Декларация разрешения Local Network для target 37 | сборка | 2027-08-25 | GP-DEADLINES | 2026-11-29 | 2027-05-29 |
| GP-VITALS | Пороги bad behavior за 28 дней: user-perceived crash rate 1,09 % в среднем и 8 % на модель телефона, ANR — 0,47 % и 8 %; выше порога Play может снизить видимость и показать предупреждение на странице. Пороги памяти по объёму RAM влияют на видимость с февраля 2027 | качество | 2027-02-01 | AND-VITALS | 2026-11-29 | 2027-02-01 |
| GP-STARTUP | Cold start от 5 с, warm от 2 с, hot от 1,5 с Android vitals считает чрезмерными; метрика — TTID | качество | — | AND-VITALS-LAUNCH | 2026-11-29 | 2027-05-29 |
| GP-IN-APP-REVIEW | Перед карточкой In-App Review и во время неё нельзя задавать вопросы, включая «Do you like the app?»; кнопка, вызывающая API, запрещена; квота закрыта и меняется без уведомления | качество | — | AND-REVIEW | 2026-11-29 | 2027-05-29 |

## App Store

| id | requirement | applies | deadline | sources | checked | recheck_after |
|---|---|---|---|---|---|---|
| AS-XCODE | Сборки собираются в Xcode 26+ с iOS 26 SDK | сборка | 2026-04-28 | APPLE-REQS | 2026-11-29 | 2027-05-29 |
| AS-AGE-RATING | Возрастной рейтинг задаётся по новой анкете | листинг | 2026-01-31 | APPLE-REQS | 2026-11-29 | 2027-05-29 |
| AS-PRIVACY-MANIFEST | Required reason APIs объявляются в Privacy Manifest (обязательно с 2024-05-01); в Expo — `ios.privacyManifests` в app config; у сторонних пакетов проверяется `PrivacyInfo.xcprivacy`, недостающие reasons Apple присылает письмом после загрузки в TestFlight | сборка | — | APPLE-REQS, EXPO-APPLE-PRIVACY | 2026-11-29 | 2027-05-29 |
| AS-2.1A | Неполные сборки и сборки, которые падают или показывают явные технические проблемы, отклоняются | ревью | — | ASRG | 2026-11-29 | 2027-05-29 |
| AS-4.8 | Приложение, где основной аккаунт создаётся через сторонний login (Google Sign-In назван прямо), предлагает равноценный сервис: сбор ограничен именем и email, email можно скрыть, взаимодействия для рекламы не собираются без согласия. Sign in with Apple этому соответствует, хотя 4.8 его не называет | вход | — | ASRG | 2026-11-29 | 2027-05-29 |
| AS-5.1.1V | Приложение без значимых функций аккаунта пускает без входа; приложение с созданием аккаунта даёт удалить его внутри приложения | вход | — | ASRG | 2026-11-29 | 2027-05-29 |
| AS-ACCOUNT-DELETION | Удаление начинается в приложении; ссылка на сайт допустима, только чтобы завершить процесс; звонок, email или чат с поддержкой не допускаются вне regulated industries; приложения с Sign in with Apple отзывают токены через Sign in with Apple REST API и обрабатывают server-to-server notifications; при живой auto-renewable подписке пользователю говорят, что биллинг продолжится через Apple; ручное удаление с понятным сроком допустимо | аккаунт | — | APPLE-DELETION, HIG-ACCOUNTS | 2026-11-29 | 2027-05-29 |
| AS-SUBS-SCREEN | Экран подписки называет подписку, срок и что она даёт; полная цена продления — заметно и локализованно; есть способ войти или восстановить покупки и ссылки на Terms of Use и Privacy Policy; «the amount that will be billed must be the most prominent pricing element»; для trial — длительность и цена после него | подписки | — | APPLE-SUBS | 2026-11-29 | 2027-05-29 |
| AS-3.1.2 | Срок auto-renewable подписки не меньше семи дней; до подписки ясно, что пользователь получит за цену; приложения, обманом ведущие к подписке, удаляются | подписки | — | ASRG | 2026-11-29 | 2027-05-29 |
| AS-5.6 | Приложение не обманывает пользователя, не ведёт к нежелательным покупкам и не поднимает цену хитростью | подписки | — | ASRG | 2026-11-29 | 2027-05-29 |
| AS-SUBS-MANAGE | Доступ к системному экрану управления подпиской, где её можно отменить, лёгкий (`showManageSubscriptions(in:)`); после отмены допустимо предложение вернуться; есть win-back offers | подписки | — | APPLE-SUBS | 2026-11-29 | 2027-05-29 |
| AS-ASSN | App Store Server Notifications V1 устарели, нужен endpoint V2; тестовое уведомление запрашивается через App Store Server API; официальная App Store Server Library есть на Swift, Java, Python и Node, на PHP — нет | billing | — | APPLE-ASSN, APPLE-SERVER-LIB | 2026-11-29 | 2027-05-29 |
| AS-ACCOUNT-TOKEN | `appAccountToken` — UUID, который приложение передаёт при покупке; App Store возвращает его в транзакции и renewal info | billing | — | APPLE-ACCOUNT-TOKEN | 2026-11-29 | 2027-05-29 |
| AS-FEES | Small Business Program: комиссия 15 % при выручке до $1M за прошлый год, 10 % для подписок после первого года | подписки | — | APPLE-SBP | 2026-11-29 | 2027-05-29 |
| AS-5.6.1 | Оценку запрашивают предоставленным API; свои окна запроса оценки запрещены | качество | — | ASRG | 2026-11-29 | 2027-05-29 |

## Submission: android

Порядок — порядок проверки перед первой отправкой. Каждый шаг называет строки таблицы выше и пункты [checklist.md](checklist.md).

1. Аккаунт: тип аккаунта разработчика и, для личного, closed test — `GP-CLOSED-TEST`; developer verification — `GP-DEV-VERIFY`; профиль Google Payments для подписок — `GP-PAYMENTS-PROFILE`.
2. Сборка: target API — `GP-TARGET-API`; AAB с проверкой 16 KB — `GP-16KB`; при target 37 — `GP-LOCAL-NETWORK`.
3. Поведение Android 16: `GP-EDGE-TO-EDGE`, `GP-PREDICTIVE-BACK`, `GP-LARGE-SCREEN`; пункты layout.6, layout.7, navigation.13.
4. Уведомления и будильники: `GP-EXACT-ALARM`; пункты permissions.2, permissions.4, permissions.6.
5. Billing: `GP-PBL`, `GP-ACK`, `GP-RTDN`, `GP-ACCOUNT-ID`; подписки и base plans созданы, RTDN включены и тестовое сообщение дошло, есть license testers.
6. Экран подписки и отмена: `GP-SUBS-DISCLOSURE`, `GP-SUBS-CANCEL`, `GP-SUBS-ELIGIBILITY`, `GP-FEES`; пункты paywall.2–paywall.6.
7. Удаление аккаунта: `GP-ACCOUNT-DELETION`; пункты account.1–account.3.
8. Data safety: `GP-DATA-SAFETY` — SDK ошибок, аналитики, покупок, push token, данные входа.
9. Качество: `GP-VITALS`, `GP-STARTUP`, `GP-IN-APP-REVIEW`; пункты performance.1–performance.6, rating.2.
10. Листинг: адрес privacy policy, категория, content rating, скриншоты.

## Submission: ios

1. Сборка: `AS-XCODE`; `AS-PRIVACY-MANIFEST`; Privacy Nutrition Labels.
2. Ревью: `AS-2.1A`; пункт performance.7.
3. Вход: `AS-4.8`, `AS-5.1.1V`; пункты sign-in.1, sign-in.4.
4. Удаление аккаунта: `AS-ACCOUNT-DELETION`; пункты account.1, account.3, account.4.
5. Подписки: `AS-SUBS-SCREEN`, `AS-3.1.2`, `AS-5.6`, `AS-SUBS-MANAGE`, `AS-FEES`; пункты paywall.2–paywall.7.
6. Серверная часть покупок: `AS-ASSN` для production и sandbox, `AS-ACCOUNT-TOKEN`.
7. Оценка: `AS-5.6.1`; пункт rating.3.
8. Листинг: `AS-AGE-RATING`.
