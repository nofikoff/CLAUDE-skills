# Mode: core

Семантическое ядро: запросы по кластерам и интенту, с частотой, у которой есть источник и дата.

- **Inputs:** `CLAUDE.md` и ADR проекта · `docs/seo/domain.md` · `docs/seo/core.csv`, если есть · источники `serp-browser`, `gsc`, `manual`
- **Outputs:** `docs/seo/core.csv` · `docs/_local/seo/serp/YYYY-MM-DD-<geo>-<query-slug>.json` · `docs/_local/seo/gsc/YYYY-MM-DD-<site>.csv` · `docs/_local/seo/loads/YYYY-MM-DD.csv`
- **Contract:** [Core CSV](../contract.md#core-csv) · [Number provenance](../contract.md#number-provenance) · [Layout](../contract.md#layout) · [Source contract](../contract.md#source-contract) · [Sources](../contract.md#sources) · [Precedence](../contract.md#precedence) · [Project map](../contract.md#project-map) · [Language](../contract.md#language)

## Procedure

`/seo core [seed …]`. The file's schema is [Core CSV](../contract.md#core-csv), the snapshots' schema is [Layout](../contract.md#layout); this procedure does not restate them. Why the city comes from browser geolocation: ADR-016 of `~/.claude`.

**Boundaries.** Network only two ways: `mcp__playwright__browser_run_code_unsafe` with the exact code `seo_core.py collect-code` printed, and `gsc_fetch.py`. Besides them only `mcp__playwright__browser_tabs`, to open the collection tab of step 4. Never edit the collector code you pass. Before the author's «да» the only writes are the raw snapshots and the load ledger, and only the scripts write them.

1. **Precedence.** Read the project's `CLAUDE.md`, then its ADRs per [Precedence](../contract.md#precedence), selected by the paths of the site's content and data. A project decision about which services or languages to target wins over this procedure — name the divergence in the answer.
2. **Chain.** Run `python3 ~/.claude/skills/seo/scripts/seo_status.py --next`. If its output line names `domain`, pass that line to the author and stop: no load, no draft.
3. **Seeds.** Every row of `Offer seeds`, or only the seeds named as arguments; an argument that is not a seed is named in the answer and not collected.
4. **Collect.** Every load, a retry included, runs in a tab of a new isolated browser context: `browser_tabs` with `action: "new"` and an `isolatedContext` name not used before in this run (`serp-<geo>-<n>`), never the shared default context. The default context is signed in to Google, and there Google forces the place of the author's IP over the browser's geolocation. An isolated context holds the place for one or two loads, then drifts to the IP place as well (measured 2026-11-22, [techdebt](../../../../docs/techdebt/2026-11-06-seo-serp-device-place-falls-back-to-ip.md)). Finish one `geo` of `Geography` before the next, because a change of `geo` costs a second results load the ledger does not count. For each `geo` × seed × its `lang`:
   `python3 ~/.claude/skills/seo/scripts/seo_core.py collect-code --query <seed> --geo <geo> --lang <lang> --suggest`.
   - Exit 1 — today's snapshot exists; read the file it names.
   - Exit 0 — pass stdout verbatim as `code` to `browser_run_code_unsafe`, then pass the tool's JSON result to
     `python3 ~/.claude/skills/seo/scripts/seo_core.py save - <<'SERP_JSON_END'` / `<json on one line>` / `SERP_JSON_END`.
   - `collect-code` exit 3 — the daily limit is reached: stop collecting, keep what is collected, and name every seed left as a gap the author can collect tomorrow.
   - `save` exit 4 naming a place the point's snapshots never named (ADR-035) — show the author both places and ask whether Google renamed the point's place; on «да» pipe the same JSON to `save - --new-place`, otherwise stop as below.
   - `save` exit 3, 4 or 5 — show its stderr as is and stop the mode; snapshots already saved stay.
   - Exit 2 from either — show stderr and stop.
5. **Search Console.** Run `python3 ~/.claude/skills/seo/scripts/gsc_fetch.py sites`. Exit 4 → ask the author: authorize now (`gsc_fetch.py auth --client-file <path>`) or skip `gsc` this run. Otherwise show the properties, suggest the one whose host matches the site address in the project's code or config, and ask which; «нет ресурса» → skip `gsc` and say so. Then `gsc_fetch.py fetch --site <siteUrl>`. Exit 3 → show stderr and stop.
6. **Candidates.** From the snapshots: `suggestions`, `paa` and the seed itself; from the Search Console snapshot: its queries; plus queries the author names. Your readings, shown as yours: which candidates are off-topic or in an untracked language (excluded and listed), and the language of each Search Console query. A Search Console query whose text names a tracked city gets that `geo`; one that names an untracked city is excluded and listed; one with no city gets a row per `geo` of its language. Titles of results are never candidates.
7. **Clusters.** Group candidates of one language by meaning — one cluster is one future page; queries that differ only by city are one cluster. `cluster` is a latin slug. Intent from wording («ціна», «записатися» → commercial or transactional; «що таке», «чи боляче» → informational). Each cluster has a main query — its most general one. Grouping, intent and the main query are your readings, shown as yours.
8. **Disputes.** For a pair you cannot place, and for a cluster whose wording does not decide intent: `collect-code` without `--suggest` for the main queries, `save` as in step 4, then `python3 ~/.claude/skills/seo/scripts/seo_core.py overlap --geo <geo> --lang <lang> <q1> <q2> …` — `один кластер` / `два кластера` decides the pair; intent comes from what the results are (prices, booking and maps → commercial or transactional; articles and encyclopedias → informational). Limit reached → leave the pair as your reading, leave intent empty, and name both.
9. **Volumes.** Ask the author for volumes from their tools — an export file or numbers in chat — with the tool and its date. A volume with a source and date fills `volume`, `volume_source`, `volume_date`; no answer → `unknown`. Search Console impressions are never a volume ([Number provenance](../contract.md#number-provenance)).
10. **Check before showing.** Pipe the draft to `python3 ~/.claude/skills/seo/scripts/seo_core.py check -` until it has no findings.
11. **Show, in chat.** Clusters with their queries, intent, volume and `target_url`, your readings, the gaps (seed without candidates, not collected because of the limit, excluded queries), then numbered questions. With `docs/seo/core.csv` present, also the output of `seo_core.py diff -` for the draft.
12. **Write, after answers and an explicit «да».** «Нет» → write nothing and stop. On the first write into `docs/seo/`, apply [Project map](../contract.md#project-map). After writing, `seo_core.py check` must exit 0.
13. **Re-run with a core present.** Rows whose volume the author did not change keep `volume`, `volume_source`, `volume_date` from the file. A `? кластер исчез` line of `diff` is a question — `map.md` may build a page on it; without an answer its rows stay in the draft.
14. **Then** run `seo_status.py --next` and show its output line.
