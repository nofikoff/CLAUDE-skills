# Domain: learning

Приложения обучения: интервальное повторение, словари, курсы. Общий канон ([checklist.md](../checklist.md) §Items, [patterns.md](../patterns.md)) доменного не содержит; пункты аудита этого домена — [checklist.md §Domain items](../checklist.md#domain-items), блок `learning`. Идентификатор в квадратных скобках — источник из [sources.md](../sources.md).

## Review screen

### Answer buttons

- Anki: Again — «your answer is incorrect or when you couldn't recall the answer»; Hard — «correct, but you had doubts»; Good — «correct, but it took some mental effort»; Easy — «took no mental effort». Там же: «If you find it hard to use four answer buttons, you can also use only Again and Good buttons» [ANKI-STUDYING]. «Hard should not be used when you forgot the answer; it is a passing grade, not a failing grade» [ANKI-DECKOPT].
- Пользователи ставят Hard на забытое: «The majority of users don't read the manual»; предложение — «make a 2 button mode and make it the default» (2024-09) [ANKI-FORUM-49092]. Запрос визуально отделить Again от Hard (2024-02-08) на 2026-11-29 не внедрён [ANKI-FORUM-40879].
- AnkiDroid слил режим двух кнопок 2024-08-16: «It is a frequently requested feature, helps a big number of users that only use two buttons» [ANKIDROID-4AF8AD3]. В AnkiMobile такого режима нет, запрос от 2025-10-24 [ANKI-FORUM-67156].
- Противоположное мнение: «Spaced repetition algorithms are hard to get right with two buttons like remembered/forgot» (2023) [HN-36183070]. Quizlet пришёл к четырём оценкам — Repeat (минуты), Hard, Okay (около дня), Easy (четыре дня и больше), повторение только на сайте [QUIZLET-SRS].

### Scheduler

- FSRS: желаемое удержание «Values between 70% and 97% are considered reasonable»; «20–30% fewer reviews than with the SM-2 algorithm» — страница сама помечает цифру как старую симуляцию [FSRS-ABC]. Anki: «The default is 90%… recommend you keep it lower than 97%» [ANKI-DECKOPT].
- SM-2: повторные провалы застревают карточку в «low interval hell»; ответ позже срока учитывается в следующем интервале [ANKI-FAQ-ALGO].
- Duolingo, half-life regression (2016): ошибка предсказания на 45 %+ ниже базовых моделей, дневная вовлечённость +12 % в операционном исследовании [SETTLES-2016].

### Backlog after a break

- Лимит повторений в день «can save you from a heart attack when returning to Anki after taking a week off»; пока долг не разобран, новые карточки останавливают; порядок при долге — «Relative overdueness» [ANKI-DECKOPT].
- Возврат без сброса: «study as normal when you return»; интервал считается от фактического времени — «Anki considers the actual time the card was unseen» [ANKI-BREAK].
- Цена долга: «quite a few people are put off of using Anki by a large amount of overdue cards after they've taken a holiday» (2026-10-12) [ANKI-FORUM-71407]; «I started dreading opening the app more and more, until I officially gave up and deleted everything» (2020) [HN-22486069].
- Предложение Backlog Recovery Planner (2026-07-21): темп +20 % или +50 %, дата обнуления долга, жёсткий дневной лимит; ответа разработчиков нет [ANKI-FORUM-70487].

### Session size, gestures, audio, undo

- Memrise Difficult Words: «unlimited amount of difficult words per course, but you will only be presented with a maximum of 20» [MEMRISE-DIFFICULT]. Clozemaster: «As many as 5 ready-for-review sentences are randomly selected by default»; интервалы по умолчанию 1, 10, 30 и 180 дней; ошибка возвращает предложение к 0 % [CLOZE-FAQ].
- AnkiMobile: тап по левой стороне экрана — красная кнопка, тапы в середине игнорируются, встряхивание по умолчанию отменяет последний ответ [ANKIMOBILE-PREFS].
- Anki по умолчанию сам проигрывает аудио карточки; «Bury review siblings» откладывает родственные карточки на следующий день [ANKI-DECKOPT].

### Context and reverse cards

- Две карточки одной заметки проверяют узнавание и воспроизведение слова [ANKI-GETTING-STARTED]. Если слово дано в предложении, интерфейс говорит, что оценивается: «What is mastered? The word? The sentence?» [CLOZE-FORUM-17925].

### Word status and known words

- LingQ: статусы 1 New, 2 Recognized, 3 Familiar, 4 Learned; «Known Words are never due for SRS review» [LINGQ-STATUS]. Жалоба: «We are forced to review words that we LingQed when we were Day 1 beginners» [LINGQ-FORUM-31498].

### Paywalled or costed review

- Duolingo energy: «Each lesson uses a little bit of energy… Energy fully recharges in about a day»; «Reviewing your mistakes at the end of a lesson doesn't use energy» [DUO-ENERGY]. Practice Hub стал бесплатным 2026-02-18 [DUO-PRACTICE-HUB].
- Quizlet Learn за лимитом: «one practice test and five rounds of learn mode», «I can't even study anymore» (2022-11-15) [BMGATOR-2022].

## Navigation of leading apps

На 2026-11-29. Скриншоты App Store обрезают tab bar, поэтому подписи взяты из help-центров, блогов и скриншотов Google Play.

| Приложение | Пункты нижней навигации | Источник |
|---|---|---|
| Babbel | Learn · Practice · Speak · Progress; Streak и Profile — сверху | BABBEL-TABS |
| Speak | Home · Free Talk · Practice · Challenge · Profile | SPEAK-TABS |
| Mondly (Android) | Explore · Learn · Review · Statistics · Social | MONDLY-TABS |
| Busuu (iOS) | Review, Community, Speak, Me; порядок и Home/Learn — UNVERIFIED | BUSUU-TABS |
| Duolingo (iOS, 2026-02-04) | только иконки: Home · Quests · Leagues · Video Call · Profile · Feed; Practice — в меню или за «•••» | DUO-CORETABS, DUO-PRACTICE-HUB |
| AnkiDroid | без tab bar: drawer Decks · Card Browser · Statistics · Settings · Help · Send feedback, FAB «+» и sync | ANKIDROID-MANUAL |

- Отдельный пункт повторения или практики — у 5 из 6 приложений с подтверждённым tab bar: Practice у Duolingo, Babbel и Speak, Review у Busuu и Mondly. Словаря отдельной вкладкой нет ни у кого из них.
- Прогресс отдельной вкладкой — у Babbel и Mondly; у Duolingo и Busuu он в профиле.

## Onboarding of leading apps

Последовательности сняты с записей экранов screensdesign; дата записи на страницах не указана.

- Duolingo: язык → откуда узнали → уровень → цель → объём → карусель функций с paywall → подготовка уведомлений → первый урок → профиль [SD-DUO]. Первый урок без аккаунта: «you're doing exercises and translating sentences within 60 seconds… You don't even need an account yet» [RC-VALUE].
- Babbel: язык → мотивация → план и social proof → цели → уведомления → демография → источник → tracking → аккаунт → paywall с 7-дневным trial [SD-BABBEL]. Урока до входа нет.
- Speak: ATT → карусель → язык → вход → четыре вопроса → построение плана → персональная сводка → уведомления → paywall с 7-дневным trial [SD-SPEAK].
- Busuu: полная регистрация и опрос до первого урока, ранний soft paywall, 7-дневный trial в годовую подписку [SD-BUSUU].
- Memrise: 6 шагов, без trial, soft paywall [SD-MEMRISE].

## Complaints at leading apps

Измерено исследованием 2026-11-29 [REVIEWS-SAMPLE]: Google Play US, 8 приложений, 6 147 уникальных отзывов 1–3★; темы посчитаны регулярными выражениями, проценты ориентировочные.

| Тема | Самая высокая доля жалоб 1–3★ в Play |
|---|---|
| Hearts и energy | Duolingo 14 % |
| Streak | Duolingo 14 % |
| Реклама | Busuu 20 %, Duolingo 15 % |
| Изменение UI после обновления | Memrise 18 % |
| Потеря прогресса и синхронизация | AnkiDroid 11 % |
| Отмена, списание, trial, возврат | Mondly 12 %, Babbel и Busuu 11 % |
| Цена, paywall, лимит free | Speak 14 %, Babbel 12 % |
| Голос, TTS, распознавание речи | Mondly 18 %, Babbel 14 % |
| Offline | не больше 3 % у любого |

Два всплеска ноября 2026 в App Store: после редизайна AnkiMobile 26.10 44 из 46 отзывов 1–2★ за две недели ругают новый интерфейс; у Speak 4.74 10 из 15 отзывов 1–2★ — про обязательное согласие отдать голос AI-провайдерам.

Метод Abdellatief (36 625 отзывов Duolingo, 2025-12-28) слабый: метки Appbot и Akkio, 35 % отзывов отброшено при расхождении меток. Доли негатива по темам там: bugs 77,7 %, pricing 66 %, notifications 73,4 %, login 80,4 % [ABDELLATIEF-2026].

## Anti-patterns

1. **Лимит действия, который тратится и на правильные ответы** (energy вместо hearts): «Even if you're perfect, you can only get about 3 lessons done» [REVIEWS-SAMPLE].
2. **Повторение за paywall или за «жизни»** [BMGATOR-2022, DUO-PRACTICE-HUB].
3. **Распознавание речи, которое блокирует прогресс**: «It just says say it again over and over» [REVIEWS-SAMPLE].
4. **Гора просроченных повторений после перерыва** [HN-22486069, ANKI-DECKOPT].
5. **Четыре кнопки оценки, где Hard читается как «не помню»** [ANKI-FORUM-49092, ANKIDROID-4AF8AD3].
6. **Авто-переход к следующей карточке без паузы** [REVIEWS-SAMPLE].
7. **Повторение, которое не запоминает, что слово трудное** [REVIEWS-SAMPLE].
8. **AI-голоса и AI-субтитры вместо ожидаемого живого содержания** [REVIEWS-SAMPLE].

## Education benchmarks

| id | fact | sources | checked | recheck_after |
|---|---|---|---|---|
| LB-01 | Education: медианная годовая цена $44.99 — самая высокая среди категорий; медианный годовой RLTV $22.82; 50,3 % trial — 5–9 дней; install → paid на iOS — 3,1 %; download → trial (D30) — 6,5 % | RC-2026 | 2026-11-29 | 2027-11-29 |
| LB-02 | Education: недельные планы дают 52 % выручки, годовые — 22 %, месячные — 9 %; пользователи trial приносят на 50,4 % больше 12-месячного LTV, чем прямые покупатели | ADAPTY-EDU | 2026-11-29 | 2027-11-29 |
| LB-03 | Education и health & fitness — самые высокие доли возвратов, 4,86 % и 4,71 % (данные 2024); в 2026 большинство категорий — 3–4 %, отдельной цифры Education нет | RC-2025, RC-2026 | 2026-11-29 | 2027-11-29 |
