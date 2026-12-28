---
name: product-baseline
description: "What every startup product must have besides its core function, for any of the author's public products (web and mobile, consumer and B2B, paid and free), one mode per run: `/product-baseline` alone reports a project's state; `/product-baseline kickoff`, `/product-baseline research <topic>`, `/product-baseline audit`. Use when the user runs /product-baseline or asks about сообщить о проблеме, обратная связь, поддержка, privacy policy, terms, cookie banner, удаление и экспорт данных, отмена подписки, кнопка отказа от договора, dunning, транзакционные письма, SPF/DKIM/DMARC, security.txt, status page, backup, инциденты, админка поддержки, что должно быть в приложении, чек-лист запуска. Native app screens and store listings belong to the neighbour skill /mobile-app; contact channels on a business landing page belong to /landing."
allowed-tools: Bash(python3 ~/.claude/skills/product-baseline/scripts/product_baseline_status.py:*), Bash(python3 ~/.claude/skills/product-baseline/scripts/kickoff_plan.py:*), Bash(python3 ~/.claude/skills/product-baseline/scripts/freshness.py:*), Read
---

# Product Baseline Skill

`/product-baseline [mode] [args]`. Where the profile and the plan live, their grammar, owners, the boundary with `/mobile-app` and `/landing`, and when a fact goes stale: `references/contract.md`. Every mode follows it; this file does not restate it.

## Modes

| Mode | Purpose | File |
|---|---|---|
| `status` | профиль и план продукта в проекте: счёт по стадиям и статусам, нарушения, открытые вопросы, пункты соседей, устаревшие факты, следующая команда | `references/modes/status.md` |
| `kickoff` | вопросы профиля по одному и план из применимых пунктов checklist по стадиям; запись — после «да» | `references/modes/kickoff.md` |
| `research` | бриф исследования одной темы: перепроверить устаревшее и закрыть пробелы реестра | `references/modes/research.md` |
| `audit` | сверка плана с кодом и страницами проекта | `references/modes/audit.md` |

## Routing

- **No mode, or `status`** → run from the current directory, ignoring any arguments:

  ```bash
  python3 ~/.claude/skills/product-baseline/scripts/product_baseline_status.py
  ```

  Print its stdout as-is, outside a code block, and add nothing. Non-zero exit or empty output → print stderr and stop: never assemble the status another way — not by reading `docs/product-baseline/` yourself, not from memory.
- **A request from the `/mobile-app` zone** — checked before the mode lookup: a native app screen, the native account-deletion screen, a store listing, a rating prompt or a store review reply, as the [Boundary](references/contract.md#boundary) defines it → name `/mobile-app audit <screen|flow>` or `/mobile-app store <android|ios>` and stop: no reading, no editing, no mode run.
- **A request from the `/landing` zone** — checked before the mode lookup too: contact channels and forms on a business landing page → name `/landing audit <page>` and stop. The request touches both zones («обе зоны») → name the commands of both skills and stop.
- **A mode from the table** → Read its file. A file without `Режим не реализован.` is a procedure: follow its `## Procedure` with the arguments given. A file containing `Режим не реализован.` is a stub: reply with its text verbatim, from the line after the `# Mode:` heading through `Режим не реализован.`, with nothing before or after it, and stop. No Write, Edit, no WebFetch or WebSearch, no browser, no `mcp__*` tool, and no doing the mode's work some other way.
- **Unknown mode** → reply with the mode and purpose columns of the table and stop.
- **A question about the canon** — whether a product needs a «Сообщить о проблеме» entry point, a withdrawal button, a cookie banner, which emails a subscription must send, what a status page or a backup drill must cover → first run `python3 ~/.claude/skills/product-baseline/scripts/freshness.py`, then answer from the rows the question is about: its block in `references/checklist.md` and the `law:`, `vendors:` and `benchmarks:` facts those rows cite in `references/law.md`, `references/vendors.md` and `references/benchmarks.md`, citing item ids, fact ids and source ids. An item switched off by a standing decision of the author (Hard rules, 4) is left out; a question about that item itself is answered with the note that it is switched off and since when. A fact the script lists as stale is rechecked or labelled per [Freshness](references/contract.md#freshness) before it is stated. A legal answer names its jurisdiction and says «не юридическая консультация». Not a mode: nothing in `docs/` is read or written.
- **Plain words instead of `/product-baseline`** («что должно быть в моём приложении», «заведи чек-лист запуска», «перепроверь правовые сроки») → the mode whose purpose matches, then exactly as if invoked. Two modes fit → name both and ask.

## Hard rules

In every mode, implemented or a stub.

1. One mode per run.
2. Draft first, then the author's consent, then writing. The scripts never write; the profile and the plan are written with Write after «да».
3. No fact without a source id of `references/sources.md` or a link read in this session; a fact past its `recheck_after` is never stated as current ([Freshness](references/contract.md#freshness)).
4. Project decisions win: an ADR or `CLAUDE.md` of the project that chose otherwise than a checklist item is named next to the item, not overridden. A standing decision of the author in `~/.claude/rules/` that switches a class of items off goes further, in the projects that rule covers: kickoff passes those items to `kickoff_plan.py --off`, which writes them to the plan as `n/a` with the reason «решение автора YYYY-MM-DD: …», and no mode lists them or asks about them. `status` counts what the plan says, so a plan written before the decision counts them as open until the next kickoff.
5. Everything said to the author is in Russian.
