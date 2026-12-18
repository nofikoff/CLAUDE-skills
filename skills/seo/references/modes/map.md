# Mode: map

Карта базы знаний практика: какие страницы строить по ядру, как они вложены друг в друга и связаны со страницами услуг и эксперта, и что из плана уже стоит на сайте.

- **Inputs:** `CLAUDE.md` и ADR проекта · `docs/seo/domain.md` · `docs/seo/core.csv` · источник `site-crawl`
- **Outputs:** `docs/seo/map.md` · `docs/_local/seo/site/YYYY-MM-DD-links.csv`
- **Contract:** [Map file](../contract.md#map-file) · [Sources](../contract.md#sources) · [Source contract](../contract.md#source-contract) · [Precedence](../contract.md#precedence) · [Project map](../contract.md#project-map) · [Language](../contract.md#language) · [Layout](../contract.md#layout)

## Procedure

`/seo map [base-url]`. The file's schema and graph rules are [Map file](../contract.md#map-file); this procedure does not restate them. Why practice comes only from the expert's interview: ADR-015 of `~/.claude`.

**Boundaries.** Network only through `site_crawl.py`, which stays on the site's own hosts. No WebFetch, WebSearch, browser or `mcp__*` tool. Never edit the site's code or content. Before the author's «да» the only write is the graph snapshot.

1. **Precedence.** Read the project's `CLAUDE.md`, then its ADRs per [Precedence](../contract.md#precedence), selected by the paths of the site's pages, templates and routes. A project decision about sections, URLs or markup wins over this procedure — name the divergence in the answer.
2. **Chain.** Run `python3 ~/.claude/skills/seo/scripts/seo_status.py --next`. If its output line names `domain` or `core`, pass that line to the author and stop: no crawl, no draft.
3. **Site addresses.** Every `base_url` of the `Site` rows of an existing `docs/seo/map.md`, in table order, else the argument, else ask. An address found in the project's config is offered as the suggested answer, never used silently. A site whose new version is not deployed yet is crawled from its local build: ask which local address serves each host, unless the project's docs already say it.
4. **Crawl.** `python3 ~/.claude/skills/seo/scripts/site_crawl.py --base-url <url> [--base-url <url> …] [--host-map <base_url>=<local> …]` — the main host first, `--host-map` per host served locally ([Sources](../contract.md#sources)). Exit 3 → show its stderr as is and stop; write nothing else. Keep the `не обойдено` number for step 9.
5. **Draft.** Read `core.csv` rows without violations (name the excluded ones) and the snapshot, then build the three tables:
   - one `hub` per service or category of `Offer seeds` that has informational clusters;
   - cluster kind from `intent`; an empty `intent` gets your own reading, shown as yours;
   - an informational cluster becomes one `entity`, or one `question` when its queries are phrased as questions, under the hub of its service; which service a cluster belongs to is your reading, shown as yours;
   - a commercial cluster attaches to the existing service page in the snapshot (your reading of which page that is, shown as yours); no such page → name it as a gap, plan no knowledge-base page in its place;
   - navigational clusters stay out of the map; clusters that differ only by city are one page;
   - every planned link: an anchor taken from the target cluster's queries, in the page's language, and a one-line reason in Russian;
   - `Pages` order: hubs first, then children by the cluster's summed `volume` on that language, `unknown` last — this is the order `article` will follow.
6. **Check before showing.** Pipe the draft to `python3 ~/.claude/skills/seo/scripts/seo_map.py check -`. Fix every finding it prints and check again; the author never sees a draft with findings.
7. **Show, in chat.** The three tables, your readings, the gaps, the excluded core rows, then numbered questions: `kb_prefix` of each host, the expert page's address, and on a first write `base_url` of each host and which of them is the main one. A row that depends on an unanswered question is shown as pending, not invented.
8. **Write, after answers and an explicit «да».** `Site` rows from answers get `manual <today>` as `source`. Before writing, list the rows left out because their question has no answer. «Нет» → write nothing and stop. On the first write into `docs/seo/`, apply [Project map](../contract.md#project-map). After writing, `seo_map.py check` must exit 0.
9. **Reconcile.** `python3 ~/.claude/skills/seo/scripts/seo_map.py reconcile --not-crawled <N>` and show its output. An `уже на сайте` line is a proposal to set `published`; it enters the map only with consent, through step 10.
10. **Re-run with a map present.** Rebuild the draft and show the difference against the file: added and removed pages and links, rows with findings. Keep `status` and `url` of existing rows; a page whose cluster left the core is a question, never a silent removal. Write only after consent.
11. **Then** run `seo_status.py --next` and show its output line.
