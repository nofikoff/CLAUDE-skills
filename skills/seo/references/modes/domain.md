# Mode: domain

Предметная область проекта для следующих режимов: какие географии и языки выдачи отслеживать, какие услуги брать зёрнами ядра, какие решения проекта ограничивают SEO.

- **Inputs:** `CLAUDE.md` и ADR проекта · данные и контент в коде проекта · ответы автора
- **Outputs:** `docs/seo/domain.md`
- **Contract:** [Domain file](../contract.md#domain-file) · [Precedence](../contract.md#precedence) · [Project map](../contract.md#project-map) · [Language](../contract.md#language) · [Layout](../contract.md#layout)

## Procedure

The file's schema, its source forms and what counts as broken are [Domain file](../contract.md#domain-file); this procedure does not restate them.

**Reading boundary.** Open only files git tracks in the project (`git ls-files`; outside git — the root without `.env*` and dependency or build directories). Never cite an ignored file as a source. No WebFetch, WebSearch, browser or `mcp__*` tool, and no edit to the site's code or content.

1. **Precedence.** Read the project's `CLAUDE.md`, then its ADRs per [Precedence](../contract.md#precedence), selecting by the paths of the data and content you are about to read. Every decision that constrains SEO — markup, URLs, page texts, who may be named on the site — is a candidate row for `Project constraints`; cite it, never retell it.
2. **Sources of truth.** Start from what the `CLAUDE.md` map names, then the data and content in code: price lists, interface dictionaries, structured data. When one fact has two sources, ask which one rules; do not pick.
3. **Draft, in chat.** Show the four tables with a source on every row, then numbered questions under them. Do not write any file at this step.
   - `Geography` is always a question — city, search area and the point whose coordinates (`lat`, `lng`) the `serp-browser` source sets in the browser are the author's call even when an address sits in the code. Offer your reading as the suggested answer; coordinates are part of that answer, never looked up silently.
   - An office address is not the search area. The question names both readings — customers searched locally, or across the whole country — and the country reading suggests the capital's point. delta.example, 2026-11-22: the draft took the regional office, the author wanted all of Ukraine, and 8 SERP loads of the daily 40 went on the office's city before Kyiv replaced it.
   - `Languages`: the languages whose results will be tracked, suggested from the project's languages; the author may drop one.
   - `Offer seeds`: one row per service or category as the project groups them, per tracked language, named as the project's own source names it. No name in a tracked language → a question; never translate it yourself.
   - A row with no source is never drafted — it becomes a question.
4. **Write, after answers and an explicit «да».** Answers become rows sourced `manual <today>`. Before writing, list the questions left unanswered — their rows are not written — and if `Geography` or `Languages` stays empty, say the `domain` step will remain open. «Нет» → write nothing and stop. On the first write into `docs/seo/`, apply [Project map](../contract.md#project-map).
5. **Re-run with a file present.** Build the draft again and show the difference against the file: added rows, removed rows, rows whose source is broken by the [Domain file](../contract.md#domain-file) rules. Write only after consent; a `manual` row the author did not change keeps its date.
6. **Then** run `python3 ~/.claude/skills/seo/scripts/seo_status.py --next` and show its output line, so the author sees whether the `domain` step closed.
