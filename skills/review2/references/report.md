# review2 — output contract

CANONICAL. Read by both skills immediately before `render`. The report is **rendered, not
written**: `~/.claude/skills/review2/scripts/review_run.py render` builds the header, the section
order, «Сводная таблица», the labels in its Issue cells, «Гипотезы», «Покрытие», the Sanity Check,
the counts and the chat receipt from the run data. Markup and literals live in that script and
nowhere else — this file never copies them. What it defines is what the model hands the script:
the prose, the finding fields and `decisions.json`.

Why the split: a count the model typed can disagree with the table it typed; a count computed from
the same records cannot. After editing any file of this skill pair, or the literals in
`review_run.py`, run `~/.claude/skills/review2/scripts/check-contract.sh`.

**CONTRACT:** the section names «Сводная таблица» and «Критические проблемы», the summary-table
column layout, the receipt prefix `Отчёт:` and the literal «Нет изменений для review» are parsed by
`orchestrate-plan` (Phase 3 R2: row counting, Criticality, the `[security]` label — from the report
FILE located via the `Отчёт:` line; only the empty-diff literal and the refusal line are read from
chat) and by `/review-fix`. They are constants of `review_run.py`; renaming one there breaks the
orchestrator silently, which is what `check-contract.sh` exists to catch.

## Run directory

```
<report dir>/
├── YYYY-MM-DD-review2-<slug>.md      # render
├── YYYY-MM-DD-review2-<slug>.json    # render — the next run's `init` reads it
└── .review2-run/                     # rewritten by every init
    ├── run.json                      # init
    ├── envelopes/<role>-<n>.json     # the session, `review_run.py envelope` — one per agent dispatch
    └── decisions.json                # the session, Write
```

- `<role>` is a key of `scripts/roles.json` (`reader`, `code-review`, `extractor`, `checker`,
  `skeptic`, `bug-hunter` … `knowledge`, `F1` … `F7`); `<n>` counts that role's dispatches from 1.
- An envelope file holds the agent's final message **as returned** — the whole reply or its last
  ```` ```json ```` block, never retyped, never corrected. A field the session re-types is the
  drift `render` exists to stop. A defective envelope goes back to its agent, not into an edit.
- A finding's id in every later file is `<envelope stem>:<its id>` — `reader-1:C3`,
  `bug-hunter-2:B1` — because shards reuse local ids.
- **`code-review-1.json` is the one envelope the session composes** (quick, [ADR-031](../../../docs/adr/adr-031-quick-review-runs-code-review-as-second-finder.md)):
  the built-in `/code-review` returns prose plus a JSON array, not an envelope. The session copies
  that array verbatim into `items`, numbering them `CR1…CRn` in returned order, and adds the
  hypotheses it derived from them — it never edits an item's text:

  ```json
  {"status": "done", "level": "high", "target": "origin/main...HEAD", "source_output": "<task output path>",
   "items": [{"id": "CR1", "file": "…", "line": 532, "summary": "…", "failure_scenario": "…"}],
   "hypotheses": [{"id": "H7", "statement": "<summary> <failure_scenario>", "source": "code-review:CR1",
                   "agreed": false, "security": false, "start_files": ["…"]}]}
  ```

  `items` never become candidates. Each takes exactly one fate — merged into a reader candidate
  through `dedupe`, or one hypothesis with `source: code-review:CR<n>` — and `render` refuses an item
  with none or two. Hypothesis ids continue the reader's `H` numbering; a repeated id is refused.

## Where the report goes

The path is decided before `init` and passed to it as `--report`. First existing directory wins;
create the last one if none exist:

1. `docs/_local/scratch/`
2. `docs/_scratch/`
3. `docs/_local/`
4. `docs/` — only if the repo has no scratch convention at all

A repo rule file (CLAUDE.md / AGENTS.md) naming a different location for author-local notes
overrides this list.

**Filename:** `YYYY-MM-DD-review2-<slug>.md`. Slug comes from the branch name (branch scope), the
branch name plus `since-<short sha>` (`since` scope — a separate file from the whole-branch review,
never an overwrite of it), or the scope keyword (`uncommitted` / `staged`); detached HEAD →
`detached-<short sha>`. Kebab-cased, English only regardless of report language. A branch name
over ~40 chars gets shortened by hand — ticket id plus the subject, not a truncation: a slug cut
mid-word stops being findable, which is the only thing the name is for. Same day + same subject →
the same path, deliberately: the file carries the latest state of the review. `init` reads the
report already at that path as the previous one before anything is overwritten, so the overwrite
loses no fix to check.

## Finding fields

Every envelope that reports a defect uses these fields — the reader's `candidates`, a finder's
`findings`, a skeptic's replacement `findings`, a checker's `finding`:

| Field | Content |
|---|---|
| `id` | local id, unique within the envelope |
| `severity` | `Critical` / `High` / `Medium` / `Low` — the levels below |
| `file`, `line`, `sites` | the first site, plus every other `path:line` the same shape occurs at |
| `issue`, `fix`, `example` | Russian prose; `example` — a short code block, optional |
| `confidence` | 0–100, deep and final only |
| `conditions` | what must hold for the defect to fire: input, state, config, order of calls |
| `why_tests_miss` | which test looks at the wrong thing, or that none exists |
| `recheck` | a command or call that shows the defect — never «read the file» |
| `semantics` | `true` when the claim depends on how the framework executes the code: ordering, priority lists, container resolution, config merging, casts, serialization. `render` also sets it on a runtime `[fix-broken]` row, where it means "the repair needs a test that walks the path" ([ADR-011](../../../docs/adr/adr-011-runtime-fix-broken-carries-semantics.md)) |
| `security` | `true` for a Security finding |

`conditions`, `why_tests_miss` and `recheck` are **mandatory at Critical and High**; `render`
refuses the run without them. A `semantics` row is fixed only together with a regression test that
walks the path in `recheck` — a test of the edited declaration proves nothing about what runs.

Criticality levels (all modes; the one definition — every other file of the pair points here):
- **Critical** — only a bug, data loss, a security vulnerability or a broken contract. A contract is what
  other code or people rely on: an API, a schema, an agreed invariant or requirement of a spec or an ADR
- **High** — race conditions, incorrect logic, performance degradation; clear layer leak, API smell, domain
  mismatch; a missing test that leaves a risky path (auth, payments, data loss) uncovered
- **Medium** — best practices violations, code smells; a missing test on any other path, or Low when little
  depends on that path
- **Low** — style, readability, minor improvements

A conflict with a style, comment, language or process rule of CLAUDE.md is graded by its effect, usually
Low or Medium: standing in the rule file does not make it a contract. A missing test is never Critical by
itself.

## `decisions.json`

The one file of the run the session writes by hand, once, after the last agent returned:

```json
{"title": "TASK-1796-030-cookies-parser",
 "scope_line": "branch vs origin/staging — tier 6–20, 14 файлов; тесты исключены",
 "coverage_line": "tier 6–20, 14 файлов; ничего не отложено",
 "roles": [{"role": "reader", "status": "dispatched",
            "dispatches": [{"shard": 1, "files": ["…"], "model": "sonnet", "profile": "reviewer", "agent_id": "a1…", "returned": true}]},
           {"role": "test-coverage", "status": "skipped", "reason": "floor rule: 2 файла / 30 строк", "files": ["…"]}],
 "dedupe": [{"keep": "bug-hunter-1:B2", "merged": ["security-1:X1"]}],
 "dispositions": {"reader-1:C1": "table", "reader-1:C2": "not_a_problem"},
 "severity": {"reader-1:C3": "Medium"},
 "flags": {"reader-1:C1": ["clarified"]},
 "decisions": [{"what": "…", "why": "…", "ref": "ADR-172"}],
 "implemented": ["…"], "good": ["…"], "edge_cases": ["…"],
 "escalation": null, "floor_line": null, "inline_reader": null}
```

- **`roles`** — exactly one record per role of the mode in `roles.json`: `dispatched` with every
  dispatch (model, profile, agent id, `returned: false` for an agent that never reported), or
  `skipped` with a reason and the files it would have read. `checker` and `skeptic` need a record
  whenever they ran. `render` runs `check` first and refuses a missing record, a skip without a
  reason, a model below the role's floor or a foreign profile. An `optional` role may also be
  `failed` with a reason and no dispatches. A `floor: null` role (`code-review`, profile `builtin`)
  records `{"model": "builtin", "profile": "builtin"}`; its floor is not checked, and «Покрытие» says so.
- **`code-review` record** (quick) — `dispatched`, or one of these reasons verbatim, because the
  receipt prints them:
  - `skipped`: `нет триггера эскалации` · `повторный прогон с prev`;
  - `failed`: `скилл недоступен` · `агент не вернул результат` · `результат не разбирается`.

  In a run `init`'ed with `--code-review-contract`, escalation is the session's `escalation` line or,
  without one, `run.json` → `escalation_auto` (quick's counted reasons, `common.md` §Start the run):
  an empty `escalation` beside a non-empty `escalation_auto` is the normal case, and `render` builds
  the line itself. `render` refuses `dispatched` without escalation or with an explicit `prev`, and
  escalation with no `code-review` record at all. When `escalation_auto` is a list
  ([ADR-034](../../../docs/adr/adr-034-review2-escalation-trigger-computed-by-init.md)) it also
  checks a `skipped` reason against the run: on escalation only `повторный прогон с prev` with an
  explicit `prev` passes (`…пропущена («<причина>»), а эскалация сработала…`), and that reason
  without an explicit `prev` is refused even with no escalation (`…а prev не передан явно…`). A run
  whose `escalation_auto` is missing or `null` — older skill text, `init` without the path list —
  keeps the checks of the first sentence only.
- **`extractor` record** (quick) — only in a widened run (`/review2` Step 2), and mandatory there:
  `dispatched`, with its envelope in place. `render` decides from the run whether it was widened and
  refuses it without one.
- **`dispositions`** — every candidate id gets exactly one fate, and `below_threshold` is `render`'s to give:
  - `table` — a row of «Сводная таблица»;
  - `not_a_problem` — the skeptic refuted it (mandatory then), or a decision below covers it;
  - `below_threshold` — deep / final confidence under the mode's bar (`THRESHOLDS` in
    `scripts/review_run.py`). Leave such an id out: `render` sets the fate after the regrades and caps of
    `verify.md` and names the finding in «Покрытие». It refuses `table` under the bar, and
    `below_threshold` on a finding that clears it or has no confidence. The cap of the
    `unconfirmed-by-author` flag comes after the bar and changes only the number shown;
  - `eliminated_by_author` — an author's answer removed it; a question left without an answer never does,
    so together with the `unconfirmed-by-author` flag `render` refuses it;
  - `hypothetical_future` — final's self-check dropped it, before any skeptic;
  - `debate` — final only: an F3 or F4 finding folded into a DEBATE entry.

  None (other than under the bar) or two → `render` refuses; a merged id takes no fate of its own. Hypotheses need none:
  their rows come from the verdicts.
- **`dedupe`** — the kept id and the ids folded into it; two roles reporting one defect is
  corroboration, and the kept finding still goes through the skeptic. In deep / final its bar and its
  row take the highest confidence among the merged copies; the severity stays its own. A `code-review-1:CR<n>` item
  merges into a reader candidate only — the reader's row keeps its severity, fix and example, and
  its Issue cell gains `(также: code-review CR<n>)`.
- **`severity`** — a grade an author's answer changed. A skeptic's re-grade comes from its own
  envelope; do not repeat it here.
- **`flags`** — `clarified`, `unconfirmed-by-author` (`verify.md` §Clarification phase).
- **`decisions`** — deliberate choices the review met and does not call defects, each with the
  ADR or spec that records it. They and every refuted finding make «Что здесь НЕ проблема».
- **`implemented`, `good`, `edge_cases`** — override the reader's in quick; deep and final have no
  reader, so the session writes them from the finder reports.
- **`escalation`** (quick Step 2), **`floor_line`** (deep / final Step 2), **`inline_reader`**
  (`partial` / `unparseable envelope` / `no result`, quick Step 3) — set only when they fired.
- final only: `contract_line` (the «Архитектурный контракт» line) and `debate`
  (`[{"area", "f3", "f4", "question"}]`).

## Prose the model writes

- **«Что реализовано»** — 3–8 bullets on WHAT the diff implements and its intent, derived from the
  diff, the commit log and the author's hint. Orientation, not critique: no findings, no severities,
  not a file-by-file changelog.
- **«Что сделано хорошо»** — 1–3 good patterns, clean abstractions, well-handled edge cases.
  **Never a claim that a finding was fixed:** «исправлено» is a hypothesis with its own verdict
  (`hypotheses.md`), and the previous run's praise of its own fix is the exact failure that
  hypothesis exists to catch.
- **Knowledge and drift** (item 7 of `checklists.md`, all modes). `knowledge[]` entries
  `{"item": "7a|7b", "what", "home", "sentence", "grep"}` — at most 3, and on a well-commented or
  CRUD diff empty is the expected outcome; `drift[]` entries (7c)
  `{"doc": "path:line", "says", "must_say", "form": "противоречие | половина правила | устарело молча", "cause"}`.
  Both propose document edits. No fix loop applies them: `/review-fix` leaves them to the author unless
  asked to bring the MR to merge
  ([ADR-056](../../../docs/adr/adr-056-review-fix-never-edits-the-oracle.md),
  [ADR-067](../../../docs/adr/adr-067-review-fix-edits-documents-when-bringing-mr-to-merge.md)).
- **Edge cases** — 3–5 inputs or states the tests must cover. None for a diff with no executable
  code (docs-only, prose config) — do not invent them to fill the section.
- **Coverage line** — the tier, the number of changed source files, what was deprioritised or left
  uncovered, in the reader's words where the reader reported a category it could not cover.
  «Ничего не отложено» is a valid and expected value; `render` appends the tooling note.
  A deep / final finder names what it left out in its envelope's `uncovered` — a list of strings, empty
  for a fully covered group — and `render` prints it under «Не покрыто» by role and group; the line does
  not repeat it, and does not claim full coverage beside it.
- **Pre-existing defects** — `pre_existing[]` entries `{"site": "path:line", "issue", "why"}` of the reader,
  a finder or a checker, admitted by `common.md` §What counts as a finding. `render` merges them by file and
  line and prints «Старые ошибки вне diff» right after «Покрытие», marked as unseen by a skeptic; the session
  adds nothing to it.

## What stays out of «Сводная таблица»

«Гипотезы», «Покрытие», «Знания без дома», «Расхождение с
документацией», «Что здесь НЕ проблема» and «Спорные предложения (DEBATE)» never become table rows.
Two exceptions, both rendered, never typed: a hypothesis whose BROKEN survived the skeptic
(`[fix-broken]` on a fix), or a fix with a runtime path that no test citation confirmed
(`[fix-unconfirmed]`; a security fix without one counts as such until the author's recorded decision
closes it, ADR-057), is a row — `hypotheses.md` §Verdict transitions; and code that conflicts with a
fixed rule (`checklists.md` §Constitution authority) is a finding like any other, at its own severity. The
reason is the consumer: `orchestrate-plan` counts every table row and drives an `implementer` fix
loop until Critical/High reach zero. That loop commits code, so it cannot write a missing ADR, edit
a drifted spec, close a finding the review itself withdrew, or pick a side of an author's fork —
such a row loops until the attempt budget is spent. Other files point here instead of restating
this.

«Старые ошибки вне diff» never becomes a row: its defects are older than the diff, no skeptic checked
them, and the author decides whether one is worth a debt entry. The `.json` record keeps them under
`pre_existing`, apart from `findings`, so `prev` never seeds a fix hypothesis from them.

«Для соседнего репо» never becomes a row either, for the same reason taken one step further: its
blocks are seam BROKENs whose fix lies in the sibling repository (or whose side nobody could
establish), and this repo's fix loop cannot commit there. The section stands before «Гипотезы»,
one header line naming the sibling, its ref, sha and clone, then the groups «Правка у соседа» and
«Сторона не определена — решает автор»; a `[security]` block in it stops `orchestrate-plan` for a
human like a `[disputed]` row. The `.json` record keeps the blocks under `sibling`, apart from
`findings`, so `prev` never seeds the next round from them. A seam fix on this side is an ordinary
row tagged `[contract]`.

## Render and the receipt

From the reviewed repo's root, after `decisions.json` is written:

```
python3 ~/.claude/skills/review2/scripts/review_run.py render --report <the path init got>
```

- **Exit 0** → print its stdout verbatim and stop. That is the receipt, the only chat output of a
  non-empty review: the `Отчёт:` line with the gitignore note, the coverage line, the severity
  counts, and the escalation, `Гипотезы:`, `Второй finder:`, `Шов:`, `Старые ошибки вне diff:` and
  `Чтение: inline` lines when they fired, in that order. The escalation line says the second finder
  already ran when it did. `Гипотезы:` is a widened run's: the ceiling, the spec package and the
  triggers, how many requirement hypotheses were checked of how many. `Шов:` names
  the sibling, the ref checked with its sha and date, how the ref was chosen, and the counts of seam
  hypotheses, `[contract]` rows and sibling blocks — or `Шов: не проверен — <причина>`; a repo
  without the declaration, or a diff outside its surface, prints none. The gitignore note is the
  one thing the reader has to notice at once — an author-local review landing in a committed folder.
- **Non-zero** → print its stderr verbatim — it starts with `Сборка отчёта отклонена:` and names
  the run directory — and stop. No report file exists, and never hand-write one instead:
  `orchestrate-plan` stops on that line rather than fixing an empty table. A refusal that names
  something the session wrote itself (a missing fate, a role record) is corrected in
  `decisions.json` and rendered again; one that names an agent's field goes back to that agent; and
  `…отправь остальные checker…` (quick and deep) means the work is not finished: send checkers for the
  unchecked hypotheses up to the limit, skeptics for any new BROKEN, and render again. A checker
  silent twice is recorded with `returned: false`, which excuses the two hypotheses it held.
- **Empty diff** → «Нет изменений для review» in chat; no `init`, no file.
