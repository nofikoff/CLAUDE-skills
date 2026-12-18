# Mode: research

Бриф исследования одной темы и его исполнение: перепроверить факты с истёкшим `recheck_after` и закрыть пробелы, не повторяя то, что уже есть в references.

- **Inputs:** тема · вывод `scripts/freshness.py` · references темы из таблицы [Topics](#topics) · [sources.md §Gaps](../sources.md#gaps)
- **Outputs:** `docs/_local/research_notes/YYYY-MM-DD-mobile-app/<topic>.md` · предложенная правка references — после «да»
- **Contract:** [Layout](../contract.md#layout) · [Freshness](../contract.md#freshness) · [Language](../contract.md#language)

## Topics

| Тема | `<topic>` в имени файла | Что пополняет | С чего начинать |
|---|---|---|---|
| `canon` | `canon` | [checklist.md](../checklist.md) §Items | Apple HIG (читается через DocC JSON `https://developer.apple.com/tutorials/data/design/human-interface-guidelines/<page>.json`: HTML рендерит JavaScript), Material 3, Android Core app quality, Android vitals, NN/g, W3C |
| `onboarding` | `onboarding` | [patterns.md](../patterns.md): первый запуск, вход, paywall, уведомления, возврат, оценка, отмена; таблица бенчмарков | Apple HIG Onboarding и Managing accounts, Android notification permission, RevenueCat State of Subscription Apps, Adapty, Airship, Batch, блоги компаний с A/B-результатами |
| `complaints` | `complaints` | [patterns.md](../patterns.md) §Complaints, §Uninstall and ratings, §Anti-patterns | рецензируемые статьи об отзывах магазинов, отчёты о причинах удаления, выгрузка отзывов (App Store RSS, библиотека выгрузки Google Play) |
| `stack-store` | `stack-store` | [store.md](../store.md), [stack.md](../stack.md) | Expo changelog и docs, npm registry, context7, Play Console Help, Android Developers, Apple Developer (Upcoming requirements, App Review Guidelines) |
| `domain:<name>` | `domain-<name>` | `domains/<name>.md` и блок `### <name>` в [checklist.md §Domain items](../checklist.md#domain-items) | документация и форумы лидеров домена, отзывы на них, исследования домена |

## Procedure

Вызов: `/mobile-app research <тема>`. Темы нет в таблице — ответь колонкой «Тема» и остановись. Всё, что режим говорит автору, — по-русски.

1. **Что устарело.** Запусти `python3 ~/.claude/skills/mobile-app/scripts/freshness.py` и возьми строки файлов темы. Это первая часть брифа: перепроверить ровно их.
2. **Что не закрыто.** Из [sources.md §Gaps](../sources.md#gaps) возьми строки, которые относятся к теме. Это вторая часть брифа.
3. **Что уже есть.** Прочитай references темы. Бриф перечисляет их факты как известные: исследование их не пересказывает и не ищет заново, кроме строк шага 1.
4. **Бриф** — по [Brief](#brief), с частями шагов 1–3 и строкой «С чего начинать» из [Topics](#topics). Покажи его автору одним блоком; запуск — после «да». Тема `domain:<name>` с новым доменом дополнительно просит каркас `domains/<name>.md`: экраны домена, решения лидеров, жалобы, бенчмарки.
5. **Исполнение.** Бриф уходит одному агенту исследования или нескольким, по одному на часть. Агенты одной сессии делят подключение Playwright и указатель текущей вкладки, поэтому правило браузера — `~/.claude/CLAUDE.md` §Playwright MCP: параллельные агенты читают через WebFetch, браузер в каждый момент держит не больше одного агента, и он начинает с `browser_tabs` `action: "new"`. Страница, которой нужен браузер, ждёт этого агента.
6. **Перенос в references.** Сверь заметки с references темы. Предложи автору один diff: только универсальные факты — без названия проекта, его решений, тарифов и его endpoint; у каждого факта источник с ID в [sources.md](../sources.md) и датой чтения; у факта с версией, сроком, ценой или отраслевой статистикой — `checked` и `recheck_after` по [Freshness](../contract.md#freshness). Закрытый пробел вычёркивается из §Gaps. Применяй через Edit только после «да», затем запусти тесты скилла: `pytest ~/.claude/skills/mobile-app/tests -q`.

## Brief

Бриф агенту содержит дословно эти требования, затем части шагов 1–3:

1. Тема и файл заметок: `docs/_local/research_notes/YYYY-MM-DD-mobile-app/<topic>.md` в корне текущего проекта, через Write; до записи `git check-ignore` подтверждает, что путь исключён из git.
2. Первоисточник сильнее пересказа: документация платформы, правила магазина, статья с данными. Пересказ (блог агентства, Medium, поисковая выдача) — только с пометкой, что первоисточник не открыт.
3. Каждое утверждение — с URL и короткой дословной цитатой на языке оригинала. Число — с датой публикации и выборкой источника.
4. Не прочитано, не открылось или не подтверждено — пометка **UNVERIFIED** с причиной (403, paywall, 404, нет первоисточника). Страница, которую WebFetch не читает, открывается в браузере по правилу шага 5, и только отказ браузера делает её недоступной.
5. Таблица `## Sources read` в начале: источник, URL, дата публикации, как прочитан (WebFetch, браузер, context7, npm registry), дата чтения.
6. Тело — по-русски, заголовки всех уровней — по-английски, цитаты — на языке оригинала.
7. Выводы для конкретного проекта, если они нужны, — в отдельном последнем разделе `## Implications for <project>`; в references он не переносится.
8. Не повторять факты из списка «уже известно»; перепроверить строки списка «устарело» и для каждой написать: подтверждено с цитатой, изменилось с новой цитатой или не открылось.
9. Последний раздел — `## Not verified`: всё, что осталось UNVERIFIED.
