# Mobile app checklist

Единственный источник пунктов аудита `/mobile-app`: режим `audit` оценивает экран или поток только по пунктам этого файла и своих не добавляет. Форма находки и файла аудита — [contract.md §Audit file](contract.md#audit-file), владельцы — [contract.md §Owners](contract.md#owners). Числа, цитаты и их контекст — в [patterns.md](patterns.md), [store.md](store.md) и [domains/](domains/); источники — [sources.md](sources.md).

Колонки пункта:

- `id` — `<block>.<n>`, номера в блоке подряд с 1.
- `check` — что проверить.
- `how` — чем это видно, через `, `: `draft` — черновик экранов или снимок экрана, `device` — сборка на устройстве или эмуляторе, `code` — исходники и конфиг приложения, `console` — Play Console или App Store Connect, `metrics` — Android vitals или аналитика приложения, `owner` — ответ автора.
- `severity` — важность по умолчанию по [Severity scale](#severity-scale) и через « — » обоснование.
- `platform` — `android`, `ios` или `both`.
- `sources` — ID из [sources.md](sources.md) через `, `.

Число из источника, опубликованного до 2020 года, стоит с годом источника в скобках: это история, а не текущая норма.

## Severity scale

| Level | Definition |
|---|---|
| `high` | блокирует путь к первой ценности, входу или покупке; нарушает правило магазина, за которое отклоняют сборку, снижают видимость или удаляют приложение; теряет данные пользователя; затрагивает большинство пользователей на ключевом экране |
| `medium` | путь работает, но находка замедляет, добавляет сомнение или трение; или тяжёлая находка на части устройств или одной платформе |
| `low` | косметика, слабое отклонение от практики платформы |

Три уровня — решение скилла 2026-11-29 по образцу `/landing`, а не шкала источника.

## Items

Блоки идут в порядке прохода аудита: от первого запуска к основному использованию, затем аккаунт, качество и обновления.

### launch

| id | check | how | severity | platform | sources |
|---|---|---|---|---|---|
| launch.1 | Экран запуска — системный SplashScreen API (в Expo — `expo-splash-screen`), без отдельной splash-`Activity` и без `windowDisablePreview` | `code` | medium — своя splash-`Activity` добавляет время старта, а с Android 12 переход на SplashScreen API обязателен | android | AND-SPLASH, AND-LAUNCH |
| launch.2 | Splash — иконка на одном непрозрачном цвете, анимация иконки не дольше 1000 мс, отложенный старт не дольше 166 мс, без branding image | `draft`, `code` | low — дизайн-правила Android не рекомендуют branding image | android | AND-SPLASH |
| launch.3 | Launch screen почти совпадает с первым экраном приложения; на нём нет текста, рекламы и логотипа, если логотип не часть первого экрана | `draft` | medium — launch screen «isn't a branding opportunity», а текст на нём не локализуется | ios | HIG-LAUNCH |
| launch.4 | Splash снимается на первом стабильном кадре, без промежуточного спиннера; удержание (`setKeepOnScreenCondition`, `preventAutoHideAsync`) — только под небольшую локальную загрузку | `code`, `device` | medium — каждая секунда удержания добавляется к старту, а второй спиннер после splash — лишнее ожидание | both | AND-SPLASH, EXPO-SPLASH |
| launch.5 | Рассказ о продукте на экране запуска не стоит; брендовая splash-картинка, если она нужна, — в начале onboarding и на время одного взгляда | `draft` | low — Apple разрешает splash только в начале onboarding и коротко | both | HIG-LAUNCH, HIG-ONBOARD, GGL-APPUX |
| launch.6 | Splash проверен на release-сборке: Expo Go и development build не воспроизводят splash Android 12+ полностью | `device` | low — проверка на dev-сборке пропускает расхождение с release | android | EXPO-SPLASH |
| launch.7 | После перезапуска приложение возвращает туда, где был пользователь; уход в фон и навигация «назад» не теряют ввод | `device` | medium — потерянное состояние заставляет повторять работу | both | HIG-LAUNCH, AND-QUALITY |

### onboarding

| id | check | how | severity | platform | sources |
|---|---|---|---|---|---|
| onboarding.1 | Первый запуск ведёт к самому продукту, а не к карусели-рассказу о нём (deck-of-cards) | `draft` | high — в исследовании NN/g на 70 участниках туториал не поднял успешность (91 % против 94 %) и сделал приложение сложнее на вид (SEQ 4,92 против 5,49, p = 0,047) | both | NNG-TUTORIALS, NNG-ONBOARD, HIG-ONBOARD |
| onboarding.2 | Onboarding, если он есть, — не больше 3–4 экранов (2015), интерактивный и пропускаемый; Skip виден на каждом экране | `draft` | medium — onboarding оправдан, только если без него нельзя начать, и пропуск обязателен | both | GGL-APPUX, HIG-ONBOARD, NNG-ONBOARD |
| onboarding.3 | Карусель, если команда её оставила: не больше трёх слайдов о пользе, а не о функциях, «Начать» и Skip на каждом слайде, показ только при первом запуске | `draft` | medium — Material 2 ограничивает модель Top User Benefits тремя слайдами; источник в архиве | both | M2-ONBOARD, NNG-ONBOARD |
| onboarding.4 | Onboarding спрашивает только то, без чего нельзя начать; выбор умещается на один экран; язык интерфейса, тема и всё, что видно из системы или использования, не спрашивается | `draft` | medium — каждый вопрос до первой ценности — шаг, на котором теряют людей | both | M2-ONBOARD, HIG-ONBOARD, HIG-SETTINGS |
| onboarding.5 | Onboarding не показывается вернувшимся пользователям; пропущенный туториал доступен из справки или настроек | `device` | low — повторный показ раздражает, а недоступный туториал не найти | both | HIG-ONBOARD, M2-ONBOARD |
| onboarding.6 | Обучение — контекстными подсказками у элемента, по одной, в одно-два предложения; функцию длиннее трёх действий подсказка не объясняет | `draft` | low — Apple предпочитает набор подсказок одному потоку | both | HIG-ONBOARD, HIG-HELP |
| onboarding.7 | Шаги onboarding отправляют события: доля завершивших, доля пропустивших и время между экранами считаются | `code`, `metrics` | medium — без событий неясно, работает ли поток («if the flow isn't working, kill it!», 2015) | both | GGL-APPUX |
| onboarding.8 | В onboarding нет лицензий и юридических текстов | `draft` | low — Apple прямо выносит их из onboarding | both | HIG-ONBOARD |

### sign-in

| id | check | how | severity | platform | sources |
|---|---|---|---|---|---|
| sign-in.1 | Приложение пускает к первой ценности без входа; вход запрашивается в момент, когда без аккаунта действие невозможно | `draft`, `device` | high — правило 5.1.1(v) требует пускать без входа, если нет значимых функций аккаунта; перенос экрана входа на несколько шагов дал Duolingo около 20 % DAU | both | ASRG, HIG-ACCOUNTS, DUO-FRR |
| sign-in.2 | Экран входа говорит, что даёт аккаунт | `draft` | medium — человек, которого остановили, должен знать, ради чего входить | both | HIG-ACCOUNTS |
| sign-in.3 | Отказ от входа подписан нейтрально («Позже»), а не потерей («Discard my progress») | `draft` | low — у Duolingo замена кнопки отказа на «Later» сдвинула метрику | both | DUO-FRR |
| sign-in.4 | Вход через сторонний сервис для основного аккаунта сопровождается равноценным вариантом по 4.8: данные ограничены именем и email, email можно скрыть, без сбора взаимодействий для рекламы без согласия | `code`, `draft` | high — без него ревью отклоняет сборку; Sign in with Apple этим условиям соответствует | ios | ASRG |
| sign-in.5 | Поля учётных данных и других чувствительных данных дают подсказки autofill | `code` | low — без подсказок менеджер паролей не заполняет поле | android | AND-QUALITY |
| sign-in.6 | Аккаунт и вход восстанавливаются на новом устройстве без ручного входа; данные и настройки переживают облачный бэкап и перенос D2D | `device` | medium — критерий качества Android App_Logins_Restoration и App_Data_Backup | android | AND-QUALITY |

### permissions

| id | check | how | severity | platform | sources |
|---|---|---|---|---|---|
| permissions.1 | При запуске не запрашивается ни одно разрешение, кроме того, без которого приложение не работает вовсе | `device` | medium — запрос раньше, чем человек понял пользу, получает отказ | both | HIG-PRIVACY, AND-QUALITY |
| permissions.2 | Разрешение на уведомления запрашивается по действию пользователя и в контексте, где ясно, зачем уведомления; промежуточное объяснение стоит, когда `shouldShowRequestPermissionRationale()` возвращает `true` | `draft`, `code` | medium — на Android 13+ уведомления новой установки выключены, и момент запроса выбирает приложение | both | AND-NOTIF, HIG-PRIVACY, HIG-ONBOARD |
| permissions.3 | Отказ в разрешении не блокирует приложение: функция деградирует, а включить её можно с экрана самой функции | `device` | high — критерий Graceful_Degradation; заблокированное приложение после отказа теряет пользователя | both | AND-QUALITY |
| permissions.4 | Канал уведомлений создан до запроса `POST_NOTIFICATIONS` | `code` | medium — без канала системный запрос на Android 13+ не появится | android | EXPO-NOTIF |
| permissions.5 | После отказа приложение не просит разрешение снова и снова | `device` | medium — навязчивые просьбы о разрешениях — частый dark pattern (nagging), и на них жалуются в отзывах | both | DIGERONIMO-2020, REVIEWS-SAMPLE |
| permissions.6 | Напоминания «примерно в это время» не используют `SCHEDULE_EXACT_ALARM` и `USE_EXACT_ALARM` | `code` | medium — на Android 14 точные будильники для новых установок запрещены по умолчанию, а `USE_EXACT_ALARM` — только календарям и будильникам | android | AND-EXACT-ALARM |

### navigation

| id | check | how | severity | platform | sources |
|---|---|---|---|---|---|
| navigation.1 | Нижняя навигация держит 3–5 разделов: меньше трёх — tabs, больше пяти — не navigation bar | `draft` | medium — Material 3 задаёт 3–5 пунктов, Apple советует меньше вкладок и без «More» | both | M3-NAVBAR, HIG-TABS |
| navigation.2 | У каждого пункта навигации есть подпись в 1–2 слова на всех языках интерфейса, без переноса, усечения и сжатия | `draft` | medium — подпись обязательна, а перевод длиннее оригинала | both | M3-NAVBAR, HIG-TABS |
| navigation.3 | Навигация видна на всех экранах разделов, кроме модальных | `draft` | medium — со спрятанной панелью человек забывает, в каком он разделе | both | HIG-TABS |
| navigation.4 | Пункты навигации не прячутся, не блокируются и не меняют место; пустой раздел объясняет, почему он пуст | `draft` | low — Apple прямо запрещает прятать и блокировать вкладки | both | HIG-TABS |
| navigation.5 | Возврат в раздел восстанавливает прокрутку и состояние; повторное нажатие активного пункта прокручивает наверх | `device` | low — поведение navigation bar по Material 3 | both | M3-NAVBAR |
| navigation.6 | Свайп по экрану не переключает разделы | `device` | low — Material 3 запрещает навигацию между разделами свайпом | both | M3-NAVBAR |
| navigation.7 | Основная навигация не спрятана за hamburger | `draft` | high — со скрытой навигацией на телефоне участники NN/g работали на 15 % медленнее, а сложность оценили на 21 % выше (2016, сайты) | both | NNG-HAMBURGER |
| navigation.8 | Tab bar служит навигации, а не действиям; badge на вкладке — только для критичного | `draft` | low — badge на всём подряд теряет значение | both | HIG-TABS |
| navigation.9 | Пункт нижней навигации не отдан рекламе или upsell | `draft` | medium — рекламные вкладки вместо пользовательских вызывают открытый протест пользователей | both | REDDIT-DUO-NAGWARE |
| navigation.10 | На экране не больше одного FAB, он — для главного созидательного действия, не перекрывает navigation bar и не остаётся при смене раздела | `draft` | low — правила FAB Material 3 | both | M3-FAB, M3-NAVBAR |
| navigation.11 | Каждое действие, доступное свайпом, доступно и видимой кнопкой; закрытие свайпом дублируется кнопкой | `draft`, `device` | medium — действие за свайпом без signifier не находят | both | NNG-SWIPE, HIG-A11Y |
| navigation.12 | Модальное окно закрывается очевидным способом; одновременно открыт один sheet; sheet закрывается свайпом вниз и при несохранённых изменениях спрашивает подтверждение | `device` | medium — правила модальности и sheets Apple | both | HIG-MODAL, HIG-SHEETS |
| navigation.13 | Системный «назад» и predictive back работают на каждом экране; при target 36 перехват идёт через поддерживаемый API, потому что `onBackPressed` не вызывается | `device`, `code` | high — экран, с которого не уйти «назад», ломает путь; при target 36 на Android 16 старый перехват молчит | android | AND-QUALITY, AND-16 |
| navigation.14 | Частые элементы управления стоят в средней и нижней части экрана | `draft` | low — туда проще дотянуться пальцем | both | HIG-IOS |

### layout

| id | check | how | severity | platform | sources |
|---|---|---|---|---|---|
| layout.1 | Цели касания не меньше 48 × 48 dp на Android и 44 × 44 pt на iOS, между целями не меньше 8 dp | `draft`, `device` | medium — маленькую или тесную цель трудно нажать; high для главного действия | both | M3-STRUCTURE, HIG-A11Y, AND-QUALITY |
| layout.2 | Размеры текста заданы в sp (`lineHeight` тоже) и Dynamic Type; текст масштабируется до 200 % без обрезки и наложений | `device` | medium — Android 14 масштабирует шрифт до 200 %, Apple советует поддержать не меньше 200 % | both | HIG-A11Y, AND-14, W3C-MOBILE |
| layout.3 | Основной текст по умолчанию 17 pt (минимум 11 pt), без light-начертаний | `draft` | low — значения по умолчанию HIG | ios | HIG-A11Y, HIG-TYPE |
| layout.4 | Длина строки текста — 45–75 символов на всех языках интерфейса | `draft` | low — критерий качества Android Line_Length | both | AND-QUALITY |
| layout.5 | Светлая и тёмная темы поддержаны, тема следует системе; своей настройки темы в приложении нет | `draft`, `device` | medium — Android требует обе темы (Theme_Support), Apple не советует свою настройку темы | both | AND-QUALITY, HIG-DARK |
| layout.6 | Приложение рисует edge-to-edge: insets системных панелей, вырезов и жестов обработаны, последний элемент списка не уходит под navigation bar | `device` | high — при target 36 на Android 16 отказаться от edge-to-edge нельзя, и необработанный inset закрывает содержимое | android | AND-E2E, AND-16 |
| layout.7 | Интерфейс работает на экранах sw600dp без фиксации ориентации и запрета изменения размера | `device` | medium — при target 36 эти ограничения на больших экранах игнорируются | android | AND-16 |
| layout.8 | Цвета заданы через color roles, а не через фиксированные hex | `code` | low — dynamic color строит палитру от обоев | android | M3-DYNCOLOR |
| layout.9 | Тактильный отклик — системные паттерны по их назначению, без злоупотребления, и его можно выключить | `device` | low — правила haptics Apple | both | HIG-HAPTICS |

### accessibility

| id | check | how | severity | platform | sources |
|---|---|---|---|---|---|
| accessibility.1 | Контраст текста не меньше 4,5:1 для мелкого текста и 3:1 для крупного, жирного и графики — в обеих темах | `draft` | medium — пороги Apple и Android Visual_Contrast | both | HIG-A11Y, AND-QUALITY |
| accessibility.2 | Активные и неактивные иконки навигации имеют контраст не меньше 3:1 к контейнеру | `draft` | low — требование Material 3 к navigation bar | both | M3-NAVBAR |
| accessibility.3 | Статус и состояние передаются не только цветом | `draft` | medium — цвет не различают часть пользователей | both | HIG-A11Y |
| accessibility.4 | Каждый интерактивный элемент имеет accessibility label (`contentDescription`); декоративные изображения скрыты от screen reader; заголовки размечены | `code`, `device` | high — кнопка без подписи для screen reader пуста | both | HIG-VOICEOVER, AND-QUALITY |
| accessibility.5 | Ключевой сценарий пройден с TalkBack и с VoiceOver | `device` | medium — проверка разметки из accessibility.4 на живом пути | both | HIG-A11Y, AND-QUALITY |
| accessibility.6 | При включённом Reduce Motion автоматические и повторяющиеся анимации отключены (`AccessibilityInfo.isReduceMotionEnabled()`) | `code`, `device` | low — требование Apple; React Native даёт запрос и событие | both | HIG-A11Y, RN-A11Y |
| accessibility.7 | Важная информация не исчезает по таймеру без явного действия | `draft` | medium — Apple просит закрывать вид явным действием | both | HIG-A11Y |
| accessibility.8 | Аудио и видео не запускаются сами без видимых контролов старта и остановки | `draft`, `device` | medium — требование Apple к воспроизведению | both | HIG-A11Y |

### states

| id | check | how | severity | platform | sources |
|---|---|---|---|---|---|
| states.1 | Ожидание дольше 1 с (2014) показывает индикатор: экран целиком — skeleton при ожидании до 10 с, отдельный модуль — спиннер, процесс дольше 10 с — прогресс с процентом | `draft`, `device` | medium — без индикатора ожидание выглядит зависанием | both | NNG-PROGRESS, NNG-SKELETON |
| states.2 | Экран показывает что-то сразу: placeholder текста и графики, пока грузится содержимое | `draft` | low — «Show something as soon as possible» | both | HIG-LOADING |
| states.3 | Ни один экран не пуст по умолчанию: пустое состояние говорит, что здесь появится и как это получить, и ведёт к действию | `draft` | medium — три правила NN/g для empty state | both | NNG-EMPTY |
| states.4 | Ошибка показана рядом с источником, без кодов и жаргона, с выходом, без потери ввода и без обвинения пользователя | `draft` | medium — правила сообщений об ошибке NN/g и Apple | both | NNG-ERRORS, HIG-FEEDBACK |
| states.5 | Alert — только для критичной и по возможности действенной информации | `draft` | low — Apple ограничивает alerts критичным | both | HIG-FEEDBACK |
| states.6 | Без сети уже загруженное содержимое доступно, а интерфейс называет, что недоступно | `draft`, `device` | medium — совет Smashing (2018); как правило платформы не подтверждён | both | SM-2018 |
| states.7 | Нажатие на воспроизведение звука в течение секунды даёт звук или индикатор подготовки | `device` | low — критерий качества Android Audio_Playback_Start | both | AND-QUALITY |

### performance

| id | check | how | severity | platform | sources |
|---|---|---|---|---|---|
| performance.1 | Cold start (TTID) короче 5 с, warm — 2 с, hot — 1,5 с; оптимизация идёт в расчёте на cold start | `metrics`, `device` | medium — Android vitals считает эти времена чрезмерными | android | AND-VITALS-LAUNCH, AND-LAUNCH |
| performance.2 | Загрузка дольше 2 с сопровождается экранным откликом | `device` | medium — критерий качества Android App_Startup_Time | android | AND-QUALITY |
| performance.3 | User-perceived crash rate ниже 1,09 % в среднем и ниже 8 % на любой модели телефона за 28 дней | `metrics` | high — выше порога Play может снизить видимость приложения и показать предупреждение на странице | android | AND-VITALS |
| performance.4 | User-perceived ANR rate ниже 0,47 % в среднем и ниже 8 % на любой модели телефона за 28 дней | `metrics` | high — та же санкция Play, что у performance.3 | android | AND-VITALS |
| performance.5 | Основные экраны отрисовывают кадр не дольше 16 мс | `device` | medium — критерий качества Android Rendering_Performance | android | AND-QUALITY |
| performance.6 | В release-сборке нет debug-библиотек | `code` | medium — критерий качества Android Production_Build_Quality | android | AND-QUALITY |
| performance.7 | Сборка не падает и не показывает явных технических проблем на ревью | `device` | high — правило 2.1(a): такие сборки отклоняют | ios | ASRG |
| performance.8 | Личные данные не пишутся в логи | `code` | high — критерий качества Android Sensitive_Data_Logging; утечка через лог — нарушение приватности | both | AND-QUALITY |

### paywall

| id | check | how | severity | platform | sources |
|---|---|---|---|---|---|
| paywall.1 | Paywall не показывается до первого опыта ценности | `draft` | medium — Apple предпочитает дать попробовать до покупки; лучшая практика — paywall сразу после понимания ценности | both | HIG-ONBOARD, RC-2026 |
| paywall.2 | Экран подписки называет подписку, её срок и что она даёт; полная цена продления локализована, а сумма списания — самый заметный ценовой элемент | `draft` | high — требования Apple к экрану подписки | both | APPLE-SUBS, ASRG |
| paywall.3 | Цена годового плана не показана главным образом через месячную; месячный план сообщает, что продлевается и списывается каждый месяц | `draft` | high — Google Play прямо запрещает оба приёма | both | GP-SUBS |
| paywall.4 | Для trial до кнопки покупки сказаны его длительность, когда он перейдёт в платную подписку, цена после него и как отменить | `draft` | high — требование обоих магазинов | both | APPLE-SUBS, GP-SUBS |
| paywall.5 | На экране подписки есть «Восстановить покупки» и ссылки на Terms of Use и Privacy Policy | `draft` | high — требование Apple к экрану подписки | both | APPLE-SUBS |
| paywall.6 | Приложение говорит, как управлять подпиской и отменить её, и ведёт в системный экран управления подписками магазина | `draft`, `device` | high — Apple требует лёгкий доступ к системному экрану отмены, Google — раскрыть путь отмены и дать онлайн-способ отмены | both | APPLE-SUBS, GP-SUBS |
| paywall.7 | Срок auto-renewable подписки не меньше семи дней | `console` | high — правило 3.1.2(a) | ios | ASRG |
| paywall.8 | Upsell и реклама не перекрывают основную задачу: не встают посреди действия, не закрывают экран целиком и закрываются | `draft`, `device` | medium — реклама — 30 % причин удаления в опросе Airship 2023, а жалобы на рекламу — в основном про её количество и частоту | both | AIRSHIP-2023-SURVEY, GAO-2020, REVIEWS-SAMPLE |
| paywall.9 | Обещанное приложением напоминание до конца trial действительно отправляется | `code`, `owner` | high — trial, ставший списанием без обещанного напоминания, — главная тема жалоб на Duolingo в BBB | both | BBB-DUO, REVIEWS-SAMPLE |
| paywall.10 | Покупка в магазине привязана к аккаунту (`obfuscatedAccountId`, `appAccountToken`), а «Восстановить покупки» возвращает её на новом устройстве | `code`, `device` | medium — непривязанная покупка — отдельная тема жалоб на лидеров | both | GP-BILLING-PARAMS, APPLE-ACCOUNT-TOKEN, REVIEWS-SAMPLE |

### notifications

| id | check | how | severity | platform | sources |
|---|---|---|---|---|---|
| notifications.1 | Тексты уведомлений не упрекают и не давят виной, в том числе после сорванной серии | `draft` | medium — сообщения после срыва серии не возвращают людей, а «слишком много уведомлений» — 18 % причин удаления в опросе Airship 2023 | both | CU-BARASCH, AIRSHIP-2023-SURVEY, REDDIT-DUO-DECEASED |
| notifications.2 | Объём уведомлений ограничен явным правилом продукта, записанным в коде или настройках, а не только ростом метрики | `code`, `owner` | medium — Duolingo не увеличивает объём без одобрения CEO и держит интервал напоминаний 23,5 часа; Android показывает пользователю, сколько уведомлений в день шлёт приложение | both | DUO-LENNY, DUO-FRR, AND-NOTIF |
| notifications.3 | Серия (streak), если она есть, защищается бесплатно, а не платным ремонтом | `draft` | medium — платный ремонт серии занесён в каталог deceptive.design, а сорванная серия уводит людей | both | DECEPTIVE-DUO, SILVERMAN-2023, GD-DUO |

### rating

| id | check | how | severity | platform | sources |
|---|---|---|---|---|---|
| rating.1 | Запрос оценки — после значимого действия, не при первом запуске, не в onboarding и не рядом с отказом или paywall | `draft`, `code` | medium — правила Apple и Google; запрос перед paywall попадает в отзывы | both | HIG-RATINGS, AND-REVIEW, REVIEWS-SAMPLE |
| rating.2 | Перед системной карточкой оценки нет вопроса «Нравится приложение?»; нет кнопки, вызывающей In-App Review API; своя кнопка «Оценить» ведёт на страницу магазина | `code` | high — Play прямо запрещает вопросы перед карточкой и кнопку-вызов API | android | AND-REVIEW |
| rating.3 | Запрос оценки — только системным API, не чаще раза в одну-две недели; система сама ограничивает показ тремя за 365 дней | `code` | medium — правило 5.6.1 запрещает свои окна оценки | ios | ASRG, HIG-RATINGS |
| rating.4 | Отзывы 1–3★ получают ответ | `console` | low — ответ повышает шанс, что автор поднимет оценку, до шести раз (4,4 % против 0,7 %; 2018) | both | HASSAN-EMSE-2018 |

### account

| id | check | how | severity | platform | sources |
|---|---|---|---|---|---|
| account.1 | Удаление аккаунта доступно внутри приложения, не спрятано (не только в Privacy Policy) и удаляет аккаунт, а не деактивирует его | `draft` | high — правило 5.1.1(v) и требование Google Play | both | ASRG, HIG-ACCOUNTS, GP-DELETION |
| account.2 | Есть веб-страница запроса удаления аккаунта и данных, и её адрес вписан в Data safety | `console` | high — Google Play требует оба пути | android | GP-DELETION |
| account.3 | Экран удаления говорит, что подписка магазина сама не отменится, и называет срок удаления | `draft` | medium — Apple требует сказать про продолжение биллинга | both | HIG-ACCOUNTS, APPLE-DELETION |
| account.4 | Удаление не требует звонка, email или чата с поддержкой; приложение с Sign in with Apple отзывает токены через REST API | `code` | high — требования Apple к удалению аккаунта | ios | APPLE-DELETION |
| account.5 | Настроек минимум; то, что приложение берёт из системы, в настройках не спрашивается | `draft` | low — правило Apple для настроек | both | HIG-SETTINGS |
| account.6 | Базовая функция не требует согласия на передачу данных третьим лицам | `draft` | high — жалобы на приватность сильнее всех остальных бьют по рейтингу (1★:2★ = 8,56, 2015) | both | KHALID-2015, REVIEWS-SAMPLE |

### updates

| id | check | how | severity | platform | sources |
|---|---|---|---|---|---|
| updates.1 | Редизайн или удаление функции выходит с переходным периодом и путём вернуть прежнее | `owner` | medium — удаление функции и изменение UI дают самый сильный рост негатива после обновления (коэффициенты 3,5 и 3,4) | both | HASSAN-TSE-2020, REVIEWS-SAMPLE |
| updates.2 | Экран объявления о переменах закрывается и не блокирует приложение | `device` | medium — незакрывающийся экран объявления попадает в отзывы 1★ | both | REVIEWS-SAMPLE |
| updates.3 | Синхронизация и переустановка не теряют прогресс; выбор «upload или download» не предлагается без объяснения последствий | `device` | high — потеря прогресса — потеря данных пользователя | both | REVIEWS-SAMPLE |

## Domain items

Пункты одного домена; аудит берёт их, только когда приложение относится к домену. Обоснование и источники — `domains/<домен>.md`.

### learning

| id | check | how | severity | platform | sources |
|---|---|---|---|---|---|
| learning.1 | Оценка ответа при повторении — две основные кнопки («не помню» / «помню»), или четыре, где «Again» визуально отделён, а «Hard» не читается как провал | `draft` | medium — большинство пользователей Anki не читают руководство и ставят «Hard» на забытое | both | ANKI-DECKOPT, ANKI-FORUM-49092, ANKIDROID-4AF8AD3 |
| learning.2 | Сессия повторения ограничена порцией, и порция видна («10 из 46»), а не весь долг | `draft` | medium — Memrise показывает не больше 20 трудных слов, Clozemaster по умолчанию 5 предложений | both | MEMRISE-DIFFICULT, CLOZE-FAQ |
| learning.3 | После перерыва работает режим наверстывания: дневной лимит, сначала самые просроченные, новые карточки на паузе до разбора долга | `draft` | high — гора просроченных повторений приводит к удалению приложения | both | ANKI-DECKOPT, ANKI-FORUM-71407, HN-22486069 |
| learning.4 | Следующая карточка открывается только по действию пользователя | `draft`, `device` | medium — авто-переход не даёт перечитать вопрос, и на него жалуются | both | REVIEWS-SAMPLE |
| learning.5 | Последний ответ можно отменить; свайпы дублируют кнопки ответа, но не заменяют их | `device` | low — undo есть у AnkiMobile, отсутствие свайпа — жалоба на AnkiDroid | both | ANKIMOBILE-PREFS, REVIEWS-SAMPLE |
| learning.6 | Повторение уже сохранённого не ограничено paywall, «энергией» или «жизнями» | `draft` | high — лимит на повторение читается как скрытая цена, а скрытая цена — второй по влиянию тип жалоб (1★:2★ = 5,63; 2015) | both | KHALID-2015, BMGATOR-2022, REVIEWS-SAMPLE |
| learning.7 | Если карточка показывает контекст, она говорит, что оценивается: слово или предложение | `draft` | low — пользователи спрашивают, что именно считается выученным | both | CLOZE-FORUM-17925 |
| learning.8 | Трудные карточки не названы пренебрежительно | `draft` | low — «leech» в Anki пользователи читают как упрёк | both | REVIEWS-SAMPLE |
| learning.9 | Известное («уже знаю») не возвращается в повторение | `draft`, `device` | low — у LingQ известные слова не попадают в повторение, а принудительное повторение старых слов вызывает жалобы | both | LINGQ-STATUS, LINGQ-FORUM-31498 |
| learning.10 | Повторение — отдельный пункт нижней навигации | `draft` | low — у 5 из 6 лидеров с подтверждённым tab bar есть Practice или Review | both | BABBEL-TABS, SPEAK-TABS, MONDLY-TABS, BUSUU-TABS, DUO-PRACTICE-HUB |
