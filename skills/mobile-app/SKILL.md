---
name: mobile-app
description: "UX and store readiness of native mobile apps for any project, one mode per run: `/mobile-app` alone reports its state; `/mobile-app research <topic>`, `/mobile-app audit <screen|flow>`, `/mobile-app screens <flow>`, `/mobile-app store <android|ios>`. Use when the user runs /mobile-app or asks about мобильное приложение, приложение на Android/iOS, React Native, Expo, onboarding, splash, стартовый экран, tab bar, нижняя навигация, paywall, push-уведомления, разрешения, удаление аккаунта, отправка в Google Play / App Store, store review, жалобы в отзывах, экраны приложения. A web page on a phone screen — mobile layout of a landing page, first screen, call to action — belongs to the neighbour skill /landing; in-app feedback, support, legal pages and other product obligations on every platform belong to /product-baseline."
allowed-tools: Bash(python3 ~/.claude/skills/mobile-app/scripts/mobile_app_status.py:*), Bash(python3 ~/.claude/skills/mobile-app/scripts/freshness.py:*), Read
---

# Mobile App Skill

`/mobile-app [mode] [args]`. Where results live, what an audit file holds, who owns a finding, where the boundary with `/landing` runs and when a fact goes stale: `references/contract.md`. Every mode follows it; this file does not restate it.

## Modes

| Mode | Purpose | File |
|---|---|---|
| `status` | что из работы над приложением в проекте есть, покрытие checklist аудитами, нарушения контракта, устаревшие факты скилла, следующая команда | `references/modes/status.md` |
| `research` | бриф исследования одной темы: перепроверить устаревшее и закрыть пробелы, не повторяя references | `references/modes/research.md` |
| `audit` | разбор черновика или живого экрана либо потока по checklist: находки с пунктом, важностью, владельцем и evidence | `references/modes/audit.md` |
| `screens` | HTML-черновики экранов одного потока из шаблона на токенах визуальной системы проекта | `references/modes/screens.md` |
| `store` | чек-лист отправки в Google Play или App Store с перепроверкой устаревших требований | `references/modes/store.md` |
| `aso` | страница приложения в магазине: название, описание, скриншоты, ключевые слова | `references/modes/aso.md` |

## Routing

- **No mode, or `status`** → run from the current directory, ignoring any arguments:

  ```bash
  python3 ~/.claude/skills/mobile-app/scripts/mobile_app_status.py
  ```

  Print its stdout as-is, outside a code block, and add nothing. Non-zero exit or empty output → print stderr and stop: never assemble the status another way — not by reading `docs/mobile-app/` yourself, not from memory.
- **A request from the `/landing` zone** — checked before the mode lookup: a web page on a phone screen, as the [Boundary](references/contract.md#boundary) defines it, whether it comes as plain words or as arguments of `/mobile-app`, a mode name in front of them included → name `/landing audit <page>` and stop: no reading, no editing, no mode run. The page is not named → the command carries the placeholder `<page>`. The request touches both zones («обе зоны») → name the commands of both skills and stop.
- **A request from the `/product-baseline` zone** — checked before the mode lookup too: an obligation of the product beyond its core function on every platform — in-app feedback or support form, user data rights beyond the native deletion screen, legal pages, email, billing, operations — as the [product-baseline Boundary](../product-baseline/references/contract.md#boundary) defines it → name `/product-baseline kickoff` and stop. The request touches both zones («обе зоны») → name the commands of both skills and stop.
- **A mode from the table** → Read its file. A file without `Режим не реализован.` is a procedure: follow its `## Procedure` with the arguments given. A file containing `Режим не реализован.` is a stub: reply with its text verbatim, from the line after the `# Mode:` heading through `Режим не реализован.`, with nothing before or after it, and stop. No Write, Edit, NotebookEdit, no WebFetch or WebSearch, no browser, no `mcp__*` tool, and no doing the mode's work some other way. Arguments are ignored; a repeated or insistent request gets the same reply.
- **Unknown mode** → reply with the mode and purpose columns of the table and stop.
- **A question about the canon** — how many tabs, whether a splash or an onboarding carousel is needed, where to put sign-in or the paywall, when to ask for notifications, what users complain about → answer from the block of `references/checklist.md` and the section of `references/patterns.md` that cover the question, citing item ids and source ids; a learning app adds `references/domains/learning.md`. Not a mode: nothing in `docs/` is read or written.
- **A question about the stack or a store rule** — an Expo version, a library choice, a Play or App Store requirement or deadline → answer from `references/stack.md` or `references/store.md`, first running `python3 ~/.claude/skills/mobile-app/scripts/freshness.py`: a row it prints is rechecked or labelled per [Freshness](references/contract.md#freshness) before it is stated.
- **Plain words instead of `/mobile-app`** («проверь онбординг приложения», «нарисуй экраны paywall», «что нужно для Google Play») → the mode whose purpose matches, then exactly as if invoked. Two modes fit → name both and ask.

## Hard rules

In every mode, implemented or a stub.

1. One screen or one flow per run. A batch request («проверь всё приложение») is refused: the author names the flow.
2. Draft first, then the author's consent, then integration through the project's own gates and process. A human always publishes, submits to a store and answers reviews.
3. No fact without a source id of `references/sources.md` or a link read in this session; a number keeps its source's date. A fact past its `recheck_after` is never stated as current ([Freshness](references/contract.md#freshness)).
4. Project decisions win: an ADR or `CLAUDE.md` of the project that chose otherwise than a checklist item or a `stack.md` row is named, not overridden.
5. Everything said to the author is in Russian.
