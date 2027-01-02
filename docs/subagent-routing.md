# Subagent routing

Which agent and model each dispatching stage of `/orchestrate-plan`, `/review2` and `/review2-full` uses, and why. The skills carry the literals and cite this file; the one section read at run time is §Tier heuristic. Agreed in package 001, tiered subagent routing, retired 2026-09-20 at `54e44c7`.

## Profiles

| Agent | effort | CLAUDE.md chain | maxTurns | tools |
|---|---|---|---|---|
| `implementer` | `xhigh` | loaded | — | Read, Write, Edit, Bash, Glob, Grep |
| `reviewer` | `high` | omitted | 300 | Read, Grep, Glob, Bash |
| `verifier` | `high` | omitted | 300 | Read, Grep, Glob, Bash, Edit, Write, Skill |

The model is not part of a profile: every dispatch passes it. A profile's `effort` is its frontmatter default, and an `Agent` call that passes `effort` overrides it (§Per-call effort), so a file stands for one (chain, turn bound, tools) combination and effort alone is no reason for a second file. `implementer.md` keeps `model: opus`, so a dispatch without `model` — an `/orchestrate-plan` text loaded before this routing existed — still gets the strong model.

A chainless agent is dispatched only with a prompt that carries what the chain would have given it — the review digest, or the step specs and package path — plus the output-language line: Russian prose, latin script for technical terms. One exception, and it is about who pays: quick's single reader builds the digest itself from the sources the prompt names and returns it in its envelope, because condensing a project's rule files in the dispatching session costs that session ≈15K tokens to serve one agent (§Measurements). Deep and final keep the digest pre-built — there it is read once for 12–14 agents.

## Stages

| Stage | Where | Agent | Model | Why |
|---|---|---|---|---|
| bundle | orchestrate-plan L3 | `implementer` | by tier: `sonnet` / `opus` | Writes code under the project's rules, so it keeps the chain. Sonnet held 381K of context in the baseline, where 71 % of implementer cost was cache reads of the growing context and Sonnet 5 was 2.5× cheaper than Opus 5 on every component. At 5.5 prices Sonnet is 2× cheaper on input, output and cache writes but equal on cache reads (§Cost), so the standard tier saves less than the baseline measured; not re-measured. |
| review-fix | orchestrate-plan R3 | `implementer` | `opus` if the findings block holds a Critical, else `sonnet` | Same contract as a bundle; a wrong fix of a Critical is the costliest miss. |
| spec-verify | orchestrate-plan L6 | `verifier` | `sonnet` | First guard behind a standard-tier bundle, hence `high` rather than `medium`; $0.44–5.07 per run against $51–53 for the bundle it checked. |
| analyze | orchestrate-plan B4.7 | `verifier` | `sonnet` | Reads the whole package and the code it describes — more than the orchestrator's own context can carry. |
| converge | orchestrate-plan C1 | `verifier` | `sonnet` | The same read as analyze. It writes `tasks.md` only; the orchestrator keeps the session pin and the ledger row. |
| quick reading pass | review2 Steps 3–4 | `reviewer` | `roles.json` | Keeps the patch out of the main session, where every later turn would re-read it at the strong tier's cache price. It also extracts the hypotheses, except in a widened run: one reader already holds the spec and the diff. |
| second finder, quick | review2 Step 3, on the escalation trigger and without `prev` | built-in `/code-review` through `Skill`, level `high` | its own (`roles.json`: `builtin`, no floor) | An independent read with no spec and no digest: on `050-example-feature` it found the defect the spec-anchored reader and checkers walked past. Its items go to the checker, never straight to the table ([ADR-031](adr/adr-031-quick-review-runs-code-review-as-second-finder.md)). |
| extractor, `deep` and a widened quick run ([ADR-070](adr/adr-070-quick-review-widens-hypotheses-on-spec-and-escalation.md)) | review2-full wave 1, review2 Step 3 | `reviewer` | `roles.json` | Turns the spec, the previous report and review-fix commits into hypotheses. It judges nothing, so the floor sits with the checker, not here. |
| finder, `deep` | review2-full | `reviewer` | `roles.json` | A finder would repeat the chain on every turn; the digest in its prompt is what it works from. |
| finder, `final` | review2-full | `reviewer` | `roles.json` | Same. |
| hypothesis checker | review2 Step 5, review2-full wave 2 (`references/hypotheses.md`) | `reviewer` | `roles.json` | Follows the runtime path into framework code, told neither side is the default. The defect four finders missed by reading a declaration was found by the strong model reading the framework ([ADR-001](adr/adr-001-deep-review-hypotheses-over-category-finders.md)). |
| skeptic | review2 `references/verify.md` verify pass | `reviewer` | `roles.json` | Refutation needs the strongest model but not its deepest search, so `high` rather than the session's effort. |
| skeptic outside a review | speckit-clarify step 10, a dispatch by hand | `reviewer` | `opus` | Same reason. No `check` reads these dispatches, so the model is the caller's to pass (`~/.claude/CLAUDE.md` §Code review). |

For the review rows the model floor and profile are data in `~/.claude/skills/review2/scripts/roles.json`, enforced by `review_run.py check` before any report is written — a static table, not a planner deciding per run ([ADR-002](adr/adr-002-review-routing-static-table-no-llm-planner.md)). This file keeps only the why.

Haiku and Fable 5.1 are not tiers. For review roles, narrow shards included, [ADR-003](adr/adr-003-haiku-not-a-review-tier.md) records 0 confirmed findings in seven runs of Haiku 4.5; `claude-haiku-5-5` has a 1M window, so the old argument that Haiku's 200K window holds neither a bundle nor a branch diff is gone, and the exclusion stands only until Haiku 5.5 is measured. Fable costs 2.5× the strong tier.

## Tier heuristic

A step's tier resolves in this order:

1. `plan-meta` key `tier: standard | strong` — always wins. Any other value is `BLOCKED: PLAN_META_INVALID` at bootstrap.
2. The step body matches a keyword below → `strong`.
3. Otherwise `standard`.

A bundle is `strong` when any of its non-skipped steps is. This file unreadable → every step without `tier` resolves to `strong`, the behaviour before routing existed.

Step body = heading to the next heading, `plan-meta` blocks and fenced code excluded — the boundaries bootstrap already uses for weight. A keyword matches case-insensitively as a whole word, with an optional plural `s`; a token containing `/` is a path and never matches (`contracts/`, `app/Auth/Guard.php`).

Keywords: `migration`, `migrate`, `schema`, `ALTER TABLE`, `authentication`, `authorization`, `auth`, `permission`, `access control`, `payment`, `encryption`, `crypto`, `security`, `breaking change`, `wire contract`.

That list is ordered, and the **first keyword in this order** that matches is the one recorded as `tier_reason`. A body naming «schema migration» matches both `migration` and `schema`, and has to resolve the same way on every run. Position in the step body is deliberately not the tiebreaker: it moves when the sentence is rephrased, so the same plan would report a different reason after an edit that changed nothing.

`/orchestrate-plan` applies it at bootstrap to every step without `tier`. `/plan-fix` writes `tier: strong` where it matches and never overwrites an existing value. `/plan` names steps where it matches while the step says `tier: standard`. A wrong call is corrected by the author in the plan.

## Fallback: the session does not know the agent

A running session learns a new agent file only when its agent list refreshes — measured 2026-09-19 at 13–16 minutes after the write, trigger not identified. Until then it answers `Agent type '<name>' not found`, as does a harness that does not load `~/.claude/agents/` at all. On exactly that error, re-dispatch once:

```
Agent(subagent_type="general-purpose", model=<the stage's model>, effort=<the profile's effort>,
      prompt="Read ~/.claude/agents/<name>.md and follow its body as your operating contract." + <the original prompt>)
```

What the fallback loses: `omitClaudeMd`, `maxTurns` and `tools` exist only in frontmatter, so it runs with the chain loaded, unbounded, on the full `general-purpose` tool set. Effort it keeps through the call parameter. `/orchestrate-plan` records it as `agent=general-purpose`, with the effort the transcript shows. `/review2` writes no record; there the fallback shows only as `agentType: general-purpose` in the subagent's `.meta.json`. A failure of the fallback dispatch itself is handled by the stage's own rule for a dead agent.

## Cost of a dispatch record

List prices per MTok by the record's `model`, verified 2026-11-06 against the claude-api skill's model table (cached 2026-10-06). That table states cache reads for the 5.5 models only; the 5.0 rows keep the 0.1× of input verified 2026-09-19:

| Model | input | output | cache read |
|---|---|---|---|
| `claude-opus-5-5` | $4 | $20 | $0.20 |
| `claude-sonnet-5-5` | $2 | $10 | $0.20 |
| `claude-opus-5` | $5 | $25 | $0.50 |
| `claude-sonnet-5` | $2 | $10 | $0.20 |

```
cost = (price_in × (input + 1.25 × cache_write) + price_cache_read × cache_read + price_out × output) / 1e6
```

Cache write at 1.25× is the 5-minute TTL, which is what subagents write: measured 2026-09-19 over 401 work-backend subagent transcripts, `usage.cache_creation` held 130 676 236 tokens under `ephemeral_5m` and 4 439 under `ephemeral_1h`. The result is a relative measure and reads the same under API billing and a subscription.

## Measurements (2026-09-19, quick-review growth re-measured 2026-09-20)

What the rollout was measured against. The package these numbers came from is retired (agreed in 001, retired at `54e44c7`), so the baselines the still-open criteria need are restated here rather than cited. Cost is list price per the formula above.

**Dispatch count — met.** The `/orchestrate-plan` smoke run put two bundles on two `implementer` dispatches with no re-dispatch, plus two `verifier` spec-verify runs. Two `/review2` quick runs took one `reviewer` reader each; the run that had a High candidate added one skeptic group, and the run without one spawned nothing.

**Finder and skeptic cost — met, roughly halved.** `/review2-full deep since 52cf4edc` on work-backend `rbac` (474 files, session `3af36a1d`): finder median **$1.26** (n=14, $0.54–2.58) against a $2.09 target, skeptic median **$0.74** (n=4, $0.41–1.12) against $2.80. Baseline before the routing: finders $2.61 (session `58e6f11b`, 20 dispatches), skeptics $3.50 (session `25ae7bc6`, 7 dispatches). Each half of a split Bug Hunter is above the finder target on its own — `docs/techdebt/2026-09-19-review2-full-finder-split-size.md`.

**Main-session growth of a quick review — met against a bound the measurement itself set.** The criterion opened at «under 20K tokens beyond the report body», a figure chosen before anyone counted the skill's own contract text; the author re-derived it at 35K on 2026-09-20, with the decomposition below as the reason. Four runs in a clone of work-backend, same two diffs before and after the fix:

| Run | Date | Changed files | `/context` growth | Report body | Growth beyond it |
|---|---|---|---|---|---|
| before the fix | 2026-09-19 | 11 | +75.9K | 3.9K | ≈56K |
| before the fix | 2026-09-19 | 58 | +98.9K | 3.9K | 95.0K |
| after | 2026-09-20 | 58 | +36.7K | 3.7K | **33.0K** |
| after | 2026-09-20 | 11 | +32.6K | 3.0K | **29.6K** |

The design property held throughout: the patch never enters the main session, and growth does not follow the diff — 11 files and 58 cost within 10 % of each other. What the fix removed was three leaks: the pre-flight built in the main session (≈15K, now the reader's, since quick has one recipient), the conditional phases read up front (≈3K, now `verify.md`), and the main session re-verifying the envelope on its own initiative — which in the 58-file run pulled the reviewed repo's `docs/CLAUDE.md` (71 114 characters) in as nested memory and cost ≈34K by itself.

What is left is the orchestrating session's own floor, and that floor is what 35K is: measured on the 58-file run, `common.md` 4.7K, `report.md` 4.3K, the `SKILL.md` body ≈3.5K, the reader's prompt with its returned envelope 8.2K, scope commands 2.5K, the rest thinking. Only one lever would move it materially — the report assembled by the reader instead of the session, which would drop `report.md` and the composing turn and land near 25K. It was weighed and not taken: skeptic verdicts and the author's clarifications arrive after the reader returns, and re-grading a finding is safe in a structured envelope and error-prone in rendered markdown.

The bill moved with the work: main session $2.17 → $1.51 and $3.03 → $1.60, the reader $1.01 → $1.95 and $1.90 → $2.60 (it builds the digest now). Per run that is $3.18 → $3.45 on the small diff and $5.12 → $4.21 on the large one — flat in total, and a third of it moved off the strong model.

**Dispatch records — met.** Four dispatches of the smoke run carry four records with every key of the contract. First record on real work: the R3 review-fix of package 028, committed as `2568cb5f` in work-backend.

**Open until the next real orchestrated package:**

- *Bundle cost.* A standard-tier bundle of the Heavy weight class has to cost at least 50 % less than bundle S6 of package 028 — session `101c646a`, `Implement S6 bundle (16.4, 17.1-17.4)`, 198 API turns, 51.2 min, peak context 609K, **$50.71**. So the bundle lands at $25.36 or below.
- *Quality did not move into the fix loop.* The final review may report no more Critical/High per 1 000 changed lines than package 028's final review, which closed at **Critical 0 · High 0** (`/review2-full deep since 52cf4edc`, 474 files, five High demoted or refuted by skeptics). The baseline is therefore zero: one surviving Critical or High fails it. That review ran `deep`, not `/review2 branch` — compare like with like.

**Not exercised by any run yet:** the `strong` branch of the review-fix tier (every run so far closed at zero Critical), `usage=unknown(died)` in a record (no agent has died), and how `maxTurns` counts against the 300 bound (no finder has come back `partial`).

**Hypothesis-driven review — 2026-09-26, work-backend branch `030-cookies-parser`.** One-shot `claude -p` runs in detached worktrees; CLI sum from `total_cost_usd`, agents at list price per §Cost as the table stood then (the checkers and skeptics ran on `claude-opus-5-5` but were priced at the Opus 5 row, $5/$25 with 0.1× cache reads, so their figures below run about 25 % above the `claude-opus-5-5` price on input, output and cache writes and 2.5× on cache reads; not re-priced):

| Run | SHA | CLI | Agents | Medians by role |
|---|---|---|---|---|
| old `deep branch` (baseline) | `2a72f90a5` | $25.29 | $18.90 | finder $0.57 (n=23), skeptic $0.36 (n=6) |
| new quick `branch` | `2a72f90a5` | $7.70 | $4.80 | reader $2.22 (n=1), checker $0.72 (n=3), skeptic $0.41 (n=1) |
| new quick `branch prev <v1 report>` | `53742dbcc` | $8.42 | $5.00 | reader $1.61 (n=1), checker $0.64 (n=4), skeptic $0.44 (n=2) |

Both quick runs found the middleware-order defect the old quick had praised as fixed; the old deep found it only through a skeptic. The new deep was not run — the author declined the spend on 2026-09-26 — so its cost is unmeasured and the deep path has had no live run.

**Second finder in quick — 2026-11-04 and 2026-11-05, work-admin `050-example-feature`** ([ADR-031](adr/adr-031-quick-review-runs-code-review-as-second-finder.md); agreed in 014, retired 2026-11-05). Review phase only, subagents included, `message.usage` summed over unique `message.id` up to the receipt. The baseline: built-in `/code-review high` and `/review2` quick run by hand in two neighbouring sessions (`92038976`, `2aa1401e`):

| | `/code-review high` | `/review2` quick |
|---|---|---|
| Wall-clock | 4 min 47 s | 17 min 30 s |
| Agents | 1 Opus | Sonnet reader + 3 checkers + 2 skeptics on Opus + main |
| cache read / write | 6.47 M / 0.27 M | 18.61 M / 0.84 M (main 5.18 M — includes cross-session chat, an upper bound) |
| output | 32.5 k | 168 k |
| Findings | 9, one false, unchecked | 10 + 5 doc drift, 2 false ones refuted before the report |

They agreed on 4 topics. The acceptance run of the merged role — `claude -p "/review2 branch"` in a detached worktree, session `26d2a112`, resumed once over the account's 5-hour limit, so part of the main session ran twice:

| | quick without the second finder | quick with it | growth |
|---|---|---|---|
| cache read | 18.61 M | 29.21 M | +57 % |
| cache write | 0.84 M | 1.61 M | +92 % |
| output | 168 k | 246 k | +46 % |
| CLI `total_cost_usd` | not taken | $6.23 + $17.36 = $23.59 | — |

`/code-review` itself cost 6.37 M / 0.20 M / 26.5 k, as on 2026-11-04; the rest of the growth is a checker and a skeptic for each of its 5 unique findings, a reader repeat over an invalid JSON envelope, and the resume. All 5 unique findings came back BROKEN and CONFIRMED. The criterion was growth under 100 %; cache write came closest.

**How the growth number is taken.** `/context` runs as a local command inside `claude -p` and costs nothing, so the run is `claude -p "<trivial prompt>"` and then, over `--resume`, `/context` → `/review2` → `/context`. The trivial prompt is load-bearing: session-start attachments — skill listing, the CLAUDE.md chain, the deferred-tool list — land with the first prompt of a session and add ≈16K that the review did not cause.

Two things that run's own output will not tell you. `duration_ms` in the `-p` JSON is not the wall-clock of the invocation: it read 8.6 min on a run that took 46 by the clock, so elapsed comes from the transcript timestamps or the output files' mtimes. And the four runs above spread over 10–46 minutes with no relation to their token counts — the long ones hold multi-minute gaps inside the agent's transcript, up to 37 minutes with no line written, while the agent did less work than a fast run of the same review. Read that as the service's pace on the day, not as a property of the skill.

Copy the report out of the worktree's `docs/_local/scratch/` before `git worktree remove --force`: the flag deletes gitignored files with the tree. On 2026-11-05 that deleted three acceptance reports: one was re-rendered from envelopes recovered from the session transcript, two are lost.

## Per-call effort

Claude Code 2.1.292 added `effort` to the `Agent` tool; passed, it overrides the agent file's frontmatter. No stage passes it except §Fallback. A tier that ever needs its own effort gets an `effort=` argument at `/orchestrate-plan` L3, never a second implementer file copying the body. `reviewer` and `verifier` differ in tools and stay two files.

**`implementer` stays at `xhigh` on both tiers — measured 2026-12-28** on `claude-opus-5-6` and `claude-sonnet-5-6`: three synthetic 4-step bundles in small Python repos, two runs per effort and bundle (one for Sonnet at `medium`). All gates, envelopes and hidden tests passed at every level, so only two blind judges (place 0–1, 1 is best) and scripted defect probes tell the levels apart. Two runs of one setup differed by up to 0.85 in place, and a real bundle is many times longer: lowering the effort takes a larger measurement than this one.

- **Rejected: `medium` for the strong tier.** It cost 29 % less ($1.29 against $1.82 a bundle) and placed higher on the two easier bundles, but on the hardest one both judges preferred `xhigh` (0.87 against 0.46), and the strong tier exists for such steps.
- **Rejected: `high` for the standard tier.** It cost 37 % less ($0.68 against $1.08), but each of its two runs on the job-queue bundle had a real defect — a job run before its time, an overflow in the backoff — and neither `xhigh` run did.

## Not now: `CLAUDE_CODE_SUBAGENT_MODEL`

Unset. Setting it to `sonnet` would also move `/commit`, `/pr-describe` and every ad-hoc `general-purpose` dispatch in every project. Revisit after these profiles have run one real package.
