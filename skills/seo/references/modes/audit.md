# Mode: audit

Аудит сайта по группе правил каталога: замер по снимкам, важность по силе доказательства, обоснование источником, конкретное действие и правка после «да». Группы — `internal-links` (внутренняя перелинковка) и `link-preview` (картинка превью ссылки).

- **Inputs:** `CLAUDE.md` и ADR проекта · `docs/seo/domain.md` · `docs/seo/core.csv`, `docs/seo/map.md`, если есть · источники `site-crawl`, `gsc` · [`../checklist.md`](../checklist.md), [`../sources.md`](../sources.md)
- **Outputs:** `docs/seo/audits/YYYY-MM-DD-<group>.md` · `docs/_local/seo/site/YYYY-MM-DD-links.csv`, `docs/_local/seo/site/YYYY-MM-DD-pages.csv`, `docs/_local/seo/gsc/YYYY-MM-DD-<site>.csv` · after a «да» on a fix — one commit per finding in the project, on the branch step 9 names
- **Contract:** [Audit file](../contract.md#audit-file) · [Layout](../contract.md#layout) · [Sources](../contract.md#sources) · [Source contract](../contract.md#source-contract) · [Number provenance](../contract.md#number-provenance) · [Precedence](../contract.md#precedence) · [Project map](../contract.md#project-map) · [Language](../contract.md#language)

## Procedure

`/seo audit <group> [base-url]`. Which rules exist, what each measures and how strong its evidence is: [`../checklist.md`](../checklist.md); this procedure measures nothing itself and adds no rule.

**Boundaries.** Network only through `site_crawl.py` and `gsc_fetch.py`. Severity, evidence, sources and numbers come from `seo_audit.py` and are never changed by hand. Before step 9 the only writes are the snapshots and, after «да», the audit file; the site's code and content change only in step 9.

1. **Group.** `python3 ~/.claude/skills/seo/scripts/seo_audit.py groups`. No `<group>` given, or it is not in the output → reply with the list and stop.
2. **Precedence.** Read the project's `CLAUDE.md`, then its ADRs per [Precedence](../contract.md#precedence), selected by the paths of templates, menus, footers and routes. A project decision about links, URLs or navigation wins over a rule — name the divergence and drop the finding's action, never the finding.
3. **Chain.** `python3 ~/.claude/skills/seo/scripts/seo_status.py --next`. Its line names `domain` → pass it to the author and stop.
4. **Snapshots.** `python3 ~/.claude/skills/seo/scripts/seo_audit.py freshness --group <group>`.
   - Crawl not fresh → `site_crawl.py` with a `--base-url` per distinct host of the `Site` rows of `docs/seo/map.md`, in table order, else the argument, else ask; one audit covers every host of the site, and the first one keeps bare paths in `page`. Exit 3 → show its stderr as is and stop.
   - Search Console not fresh → as step 5 of [`core.md`](core.md): `gsc_fetch.py sites`, suggest the property whose host matches the site, ask, then `gsc_fetch.py fetch --site <siteUrl>`. Exit 4 or «нет ресурса» → say what the author has to do and go on with `--no-gsc`. Exit 3 → show stderr and stop.
5. **Measure.** `python3 ~/.claude/skills/seo/scripts/seo_audit.py run --group <group> [--no-gsc]`. Exit 1 → show the catalog findings as they are and stop: the catalog is fixed in `~/.claude`, never in the project. Exit 3 → show stderr and stop.
6. **Justify and act.** For each finding read the project files where the link lives (template, component, content file) and set:
   - `action_type`: `code` — the link is in a template, menu or file of this repository; `content` — it is in the text of a page; `external` — it lives in a CMS or anywhere outside the repository;
   - `action`: what changes and where — the page, the place in it, the anchor taken from the queries of the target's cluster in `core.csv` on the page's language, or which address replaces which. The finding's `facts` carry the donors, anchors and final addresses to build it from.
   The justification shown to the author is the `title` and `url` of the finding's sources from `sources.md` with their class.
7. **Show, in chat.** Findings ordered by severity, each with its rule, measurement, class and sources; a finding of class `D` or `E` carries the word «гипотеза». Then `## Skipped` with reasons, the PageRank table, and numbered questions. Nothing is written before an explicit «да».
8. **Write.** Pipe `[{"key", "action_type", "action"}, …]` — one entry per finding key of step 5 — to `seo_audit.py render --group <group> --actions - [--no-gsc]`. Exit 1 → fix the actions it names and run again. On the first write into `docs/seo/`, apply [Project map](../contract.md#project-map).
9. **Fix.** One finding at a time, never as a batch:
   - before the first fix run `git status --porcelain` in the project; changes in files other than the ones this run wrote (the audit file, the [Project map](../contract.md#project-map) line in `CLAUDE.md`) → list them and stop this step, no stash;
   - `code` → show the exact edit and ask «да» for this finding. On «да»: the edit on the branch checked out, or, where the project's process asks for a separate one, on one project branch per audit run, created only on the author's «да» to a single question before the first fix, because a branch is the author's call (`~/.claude/CLAUDE.md` §Git Branches; for the rest the branch and commit process of the project's `CLAUDE.md` wins), the project's own checks named in its `CLAUDE.md`, then a commit through `/commit` of this finding's edit alone — it leaves out the files this run wrote, which stay uncommitted; then set the finding's status to `applied <today>` in the audit file. A check fails → revert this finding's edit, no commit, status stays `open`, name the check that failed;
   - «нет» → status `rejected: <the reason given>`, or `rejected: без причины`;
   - `content` → a draft paragraph in the page's language where the only new things are the link and its anchor — no claim «из практики» (ADR-015 of `~/.claude`); the page's text is not edited;
   - `external` → an instruction for the webmaster; nothing outside the repository is touched;
   - push, merge request and the commit of the audit file are the webmaster's decision.
10. **Then** run `seo_status.py --next` and show its output line.
