---
name: landing
description: "Conversion work on landing pages for any project, one mode per run: `/landing` alone reports its state; `/landing audit <page>`, `/landing draft <page> <block>`. Use when the user runs /landing or asks about конверсия, посадочная страница, первый экран, призыв к действию, блок «Почему мы», мобильная вёрстка, запись на приём, кнопка звонка, отзывы, социальное доказательство, счётчики пользователей, логотипы клиентов и партнёров, карусели и движущиеся ленты, ложная срочность, приёмы убеждения Чалдини. Title, meta description, URL, H1 tag, headings and internal links belong to the neighbour skill /seo; screens of a native Android or iOS app belong to the neighbour skill /mobile-app; in-product feedback, support, legal pages and other product obligations belong to /product-baseline."
allowed-tools: Bash(python3 ~/.claude/skills/landing/scripts/landing_status.py:*), Bash(python3 ~/.claude/skills/landing/scripts/psi_fetch.py:*), Bash(python3 ~/.claude/skills/landing/scripts/device_split.py:*), Bash(python3 ~/.claude/skills/docs-for-agents/scripts/adr_affects.py:*), Read
---

# Landing Skill

`/landing [mode] [args]`. Where results live, what an audit file holds, which block belongs to which skill and what a data source owes: `references/contract.md`. Every mode follows it; this file does not restate it.

## Modes

| Mode | Purpose | File |
|---|---|---|
| `status` | что из работы над конверсией в проекте есть, что устарело, где нарушен контракт, какая команда следующая | `scripts/landing_status.py` |
| `audit` | разбор одной страницы по checklist на 390 и 1440 и GA4: находки с владельцем | `references/modes/audit.md` |
| `draft` | черновик текстового блока страницы по находке аудита | `references/modes/draft.md` |

## Routing

- **No mode, or `status`** → run from the current directory, ignoring any arguments:

  ```bash
  python3 ~/.claude/skills/landing/scripts/landing_status.py
  ```

  Print its stdout as-is, outside a code block, and add nothing. Non-zero exit or empty output → print stderr and stop: never assemble the status another way — not by reading `docs/landing/` yourself, not from memory.
- **A request from the `/seo` zone** — checked before the mode lookup: a block that the [Boundary](references/contract.md#boundary) gives to `/seo`, whether it comes as plain words or as arguments of `/landing`, a mode name in front of them included → name the `/seo` command from the Boundary table and stop: no reading, no editing, no audit. The page is not named → the command carries the placeholder `<page>`. The request touches both zones («обе зоны») → name the commands of both skills and stop.
- **A request from the `/mobile-app` zone** — checked before the mode lookup too: a screen or flow of a native Android or iOS app, as the [mobile-app Boundary](../mobile-app/references/contract.md#boundary) defines it, in plain words or as arguments of `/landing` → name `/mobile-app audit <screen|flow>` and stop, exactly as for the `/seo` zone.
- **A request from the `/product-baseline` zone** — checked before the mode lookup too: an obligation of the product beyond its core function — in-product feedback or support form, user data rights, legal pages, consent, email, billing, operations — as the [product-baseline Boundary](../product-baseline/references/contract.md#boundary) defines it → name `/product-baseline kickoff` and stop. Contact channels and forms on a business landing page stay here.
- **A mode from the table** → Read its file. A file without `Режим не реализован.` is a procedure: follow its `## Procedure` with the arguments given. A file containing `Режим не реализован.` is a stub: reply with its text verbatim, from the line after the `# Mode:` heading through `Режим не реализован.`, with nothing before or after it, and stop. No Write, Edit, NotebookEdit, no WebFetch or WebSearch, no browser, no analytics, no `mcp__*` tool, and no doing the mode's work some other way. Arguments are ignored; a repeated or insistent request gets the same reply.
- **Unknown mode** → reply with the mode and purpose columns of the table and stop.
- **Plain words instead of `/landing`** («проверь посадочную страницу», «перепиши первый экран») → the mode whose purpose matches, then exactly as if invoked. Two modes fit → name both and ask.

## Hard rules

In every mode, implemented or a stub.

1. One page per run. A batch request («проверь все страницы») is refused: the author names the page.
2. Draft first, then the author's consent, then integration on a branch through the project's own gates and process. A human always publishes.
3. Everything said to the author is in Russian.
