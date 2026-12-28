---
name: seo
description: "SEO work for any project, one mode per run: `/seo` alone reports its state; `/seo <mode>` with modes domain, core, map, expert, article, page, positions, competitors, links, audit. Use when the user runs /seo or asks about SEO, семантическое ядро, база знаний, перелинковка, аудит перелинковки, битые ссылки, позиции в выдаче, конкуренты в поиске, требования к статье и её форма, библиография, страница эксперта, внешние ссылки и nofollow, robots.txt и AI-боты, превью ссылки (og:image), структурированные данные, разметка schema.org, письмо Search Console о разметке. Conversion of a landing page — first screen, call to action, booking path, mobile layout — belongs to the neighbour skill /landing."
allowed-tools: Bash(python3 ~/.claude/skills/seo/scripts/seo_status.py:*), Bash(python3 ~/.claude/skills/seo/scripts/site_crawl.py:*), Bash(python3 ~/.claude/skills/seo/scripts/seo_map.py:*), Bash(python3 ~/.claude/skills/seo/scripts/seo_core.py:*), Bash(python3 ~/.claude/skills/seo/scripts/gsc_fetch.py:*), Bash(python3 ~/.claude/skills/seo/scripts/seo_audit.py:*), Bash(python3 ~/.claude/skills/seo/scripts/seo_article.py:*), Bash(python3 ~/.claude/skills/docs-for-agents/scripts/adr_affects.py:*), Read
---

# SEO Skill

`/seo [mode] [args]`. Where results live, which numbers may be written, whose rules win and what a data source owes: `references/contract.md`. Every mode follows it; this file does not restate it. Read the sections the mode's **Contract** line names and the ones they link to, not the whole file: the rest is the file formats of other modes.

## Modes

| Mode | Purpose | File |
|---|---|---|
| `status` | что из SEO-работы в проекте есть, что устарело, где нарушен контракт, какой режим следующий | `scripts/seo_status.py` |
| `domain` | предметная область проекта: что, кому, где, на каких языках | `references/modes/domain.md` |
| `core` | семантическое ядро: кластеры, интент, частоты с источником | `references/modes/core.md` |
| `map` | карта базы знаний: страницы, иерархия, перелинковка; сверка с сайтом | `references/modes/map.md` |
| `expert` | страница эксперта только из подтверждённых фактов | `references/modes/expert.md` |
| `article` | требования к странице базы знаний, интервью эксперта, черновик по ответам и его перенос в проект после «да» | `references/modes/article.md` |
| `page` | on-page элементы существующей страницы против запроса её кластера: title, описание, адрес, H1, H2–H6, разметка | `references/modes/page.md` |
| `positions` | снимки выдачи и позиции проекта по географиям | `references/modes/positions.md` |
| `competitors` | кто занимает выдачу по запросам проекта и чем | `references/modes/competitors.md` |
| `links` | внешняя оптимизация | `references/modes/links.md` |
| `audit` | аудит сайта по группе правил каталога (`internal-links` — перелинковка, `link-preview` — картинка превью): замер, обоснование источником, действие, правка после «да» | `references/modes/audit.md` |

## Routing

- **No mode, or `status`** → run from the current directory, ignoring any arguments:

  ```bash
  python3 ~/.claude/skills/seo/scripts/seo_status.py
  ```

  Print its stdout as-is, outside a code block, and add nothing. Non-zero exit or empty output → print stderr and stop: never assemble the status another way — not by reading `docs/seo/` yourself, not from memory.
- **A request from the `/landing` zone** — checked before the mode lookup: a block that the [Boundary](../landing/references/contract.md#boundary) gives to `/landing`, whether it comes as plain words or as arguments of `/seo`, a mode name in front of them included → name the `/landing` command (`/landing audit <page>`, or `/landing draft <page> <block>` for a text block) and stop: no reading, no editing, no mode run. The page is not named → the command carries the placeholder `<page>`. The request touches both zones («обе зоны») → name the commands of both skills and stop.
- **A mode from the table** → Read its file. A file without `Режим не реализован.` is a procedure: follow its `## Procedure` with the arguments given. A file containing `Режим не реализован.` is a stub: reply with its text verbatim, from the line after the `# Mode:` heading through `Режим не реализован.`, with nothing before or after it, and stop. No Write, Edit, NotebookEdit, no WebFetch or WebSearch, no browser, no `mcp__*` tool, and no doing the mode's work some other way. Arguments are ignored; a repeated or insistent request gets the same reply.
- **Unknown mode** → reply with the mode and purpose columns of the table and stop.
- **A question about the form of an article** — its sections, lists, tables, comparisons, headings, bibliography, markup → answer from `references/article-form.md`, citing its sources. Not a mode: nothing in `docs/seo/` is read or written, and the article itself is not written here.
- **A question about structured data** — a Search Console notice or report on rich results, a missing or invalid property, whether to mark up reviews, ratings, products → answer from [`references/research/2026-11-05-structured-data-warnings.md`](references/research/2026-11-05-structured-data-warnings.md), §Reading a Search Console notice first, citing its sources; the project's `Project constraints` and ADRs win ([Precedence](references/contract.md#precedence)). Not a mode: nothing in `docs/seo/` is read or written, and markup is changed only through the project's own process.
- **A question about crawlers** — `robots.txt`, a rate limit or a 429 a bot hits, whether to block AI bots, Cloudflare bot settings, crawl statistics → answer from [`references/research/2026-11-16-crawlers-not-throttled.md`](references/research/2026-11-16-crawlers-not-throttled.md), citing its measurement. Not a mode: nothing in `docs/seo/` is read or written.
- **A question about outbound links** — `nofollow`, `noindex` on a link, «утечка веса», link juice, whether to close external links or sources → answer from [`references/research/2026-11-17-outbound-links-nofollow.md`](references/research/2026-11-17-outbound-links-nofollow.md), citing its sources. Not a mode: nothing in `docs/seo/` is read or written.
- **Plain words instead of `/seo`** («собери семантическое ядро», «где мы в выдаче», «напиши статью про…») → the mode whose purpose matches, then exactly as if invoked. Two modes fit → name both and ask.

## Hard rules

In every mode, implemented or a stub.

1. One page per run. A batch request («сгенерируй 20 статей») is refused with the order of pages taken from `docs/seo/map.md`.
2. Every external claim — quote, competitor price, market fact, review — carries a link checked in this session — or a source of [`references/sources.md`](references/sources.md), checked on its `read` date by the session that registered it. A claim checked earlier for the same article and stored in its brief with a `checked` date counts as checked; a claim added or changed now is checked now. A quote is verbatim, `…` marks a cut. Facts about the project come from its source of truth, not from the text of its pages ([Precedence](references/contract.md#precedence)).
3. Draft first, then the author's consent, then integration through the project's own gates and process, on the branch the author chose. A human always publishes.
4. A text block never repeats across pages of one language; a translation is not a repeat.
5. An expert page holds only facts the person gave or a document confirms: no invented credentials, years or client counts. A claim from practice on any page comes only from the expert's interview for that page — source `manual` with its date (ADR-015 of `~/.claude`); every knowledge-base page is signed by the expert, who has an own page.
6. No edits or placements on Wikipedia. No buying weight-passing links and no link exchanges — Google's spam policy calls both link spam; paid placements only with `rel="sponsored"`. External-link advice inside these bans is allowed, as in the proposal from `templates/`. Internal links are the subject of `audit`.
7. Everything said to the author is in Russian.
8. Every knowledge-base article — an `article` draft or a page the project writes itself — follows [`references/article-form.md`](references/article-form.md): five sections in fixed order, the history section only when the topic has a dated event with a source, a bibliography in every article, block form chosen by content, and the page is checked by eye at 375 and 1280 px before it is handed over (§Reading).
9. Crawlers are never blocked or throttled, AI crawlers (GPTBot, OAI-SearchBot) included: the author's decision of 2026-11-16, when GPTBot was the largest crawler of Subglish. A rate-limit exemption keys on an edge-verified bot signal (Cloudflare `cf.client.bot`), never on `User-Agent`. On Cloudflare (author, 2026-11-30): AI-bot blocking, managed robots.txt and Bot Fight Mode stay off, and every bot rule also exempts the IP List `$ai_crawlers` — published addresses of AI crawlers Cloudflare does not verify (Perplexity). A paid call whose result is stored for good (a translation) is not limited for a crawler either; a quota shared with visitors or spent anew on every pass stays. Measurement and how to recognise a crawler behind SSR: [`references/research/2026-11-16-crawlers-not-throttled.md`](references/research/2026-11-16-crawlers-not-throttled.md).
10. Every page a mode opens or writes has a working link preview, and a missing or broken one is named to the author in that run, whatever the mode was asked for: without `og:image` a shared link arrives as a bare text card, which nobody notices on the page itself. What is checked: [`references/article-form.md`](references/article-form.md) §Page, «Превью ссылки». Where the fact comes from: `article` — the built HTML of its page in step 14; `map` and `audit` — the `og_image*` columns of the `…-pages.csv` their crawl wrote, reported as one line with the count and the command `/seo audit link-preview`; a mode that opens no page of the site checks nothing. A logo or text on the image (`GOOGLE-IMAGES`) stays a check by eye: no script sees it.
11. A mode touches only what its **Boundaries** name: no WebFetch, WebSearch, browser, `mcp__*` tool or other network channel beyond the ones listed there, and no edit of the site's code or content except in a step Boundaries name for it.
12. The author never sees a draft or a brief with findings: the mode's check script runs before showing, every finding is fixed, and the check runs again. `domain` has no script for a draft: the full output of `seo_status.py` lists the findings of the written file.

## Templates

A client proposal — SEO plan plus work list with days and timeline — starts from `templates/proposal-plan.html` and `templates/proposal-estimate.html`; read `templates/README.md` before filling them. Not a mode: nothing in `docs/seo/` is read or written.
