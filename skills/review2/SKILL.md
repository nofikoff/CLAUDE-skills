---
name: review2
description: "The default code review of the current diff — one reading pass, checkers on its hypotheses, skeptics on Critical/High. Use when the user runs /review2 or asks to review the current changes. Keys: (empty)=uncommitted+untracked, falls back to vs base on a clean tree; `branch`=vs base; `staged`=staged only; `since <ref>`=commits after ref; `prev <path>`=the previous report whose fixes to re-check. `deep` and `final` are /review2-full, which only the user starts — this skill names that command when an argument token asks for one."
disable-model-invocation: false
allowed-tools: Bash, Read, Write, Grep, Glob, AskUserQuestion, Agent, Skill
---

Act as a Senior developer and perform a tough but constructive code review.

**Arguments:** "$ARGUMENTS"

## Step 0 — Routing (before any read)

Split the arguments on whitespace. If any **whole token** is exactly `deep` or
`final`, this skill does not run the review. Print one line and stop:

`Режим <token> — отдельная команда: /review2-full <the arguments verbatim>`

`/review2-full` is user-invoked only (`disable-model-invocation: true`): a deep
run costs an order of magnitude more than quick, and that is a price the user
chooses by typing the command, not one a model incurs on their behalf. Do not
read the diff first.

Everything else — _(empty)_ / `branch` / `staged` / `since <ref>` / `prev <path>` plus any
free text — is this skill's own: a quick review. Token rule (substrings, free text, the
`quick` no-op, what `since` and `prev` consume): `common.md` §Scope.

## Step 1 — Shared contract, read in this order

Five files hold what both review skills share. This skill keeps no second copy
of anything in them, and the order below is load-bearing: an empty diff must cost
one file, not five.

1. **Now:** `~/.claude/skills/review2/references/common.md` — base-branch
   detection, the scope table (untracked files included), `prev`, the
   auto-fallback, the diff-size tiers, the **project-contract pre-flight**
   (§Project contract: in quick the reading agent builds the digest, this session
   does not) and the admissibility rules («What counts as a finding»). Resolve
   the scope and run the empty-diff gate from **names only**: the scope table's
   commands with `--name-only`, `git ls-files --others --exclude-standard` for
   untracked names; the size is `init`'s `source_files`. The patch itself is read
   in Step 3, never in this session.
   **Empty diff → print «Нет изменений для review» and stop: no further reads, no
   pre-flight, no `init`, no report file.**
2. **After the gate:** `~/.claude/skills/review2/references/report.md` — where the
   report goes (the path `init` needs), and later `decisions.json` and `render`.
   Then run `init` (`common.md` §Start the run) with `--code-review-contract --hypothesis-contract`.
3. **Not here:** `~/.claude/skills/review2/references/checklists.md` — canonical
   items 5–8, read by the reading agent in Step 3.
4. **Only if the reader returned hypotheses, or before Step 3 when Step 2 widened the run:**
   `~/.claude/skills/review2/references/hypotheses.md` — the checker prompt of Step 5 and, for a
   widened run, the extractor prompt. The extracting agent reads its extraction rules itself.
5. **Only if the run reaches the phase:** `~/.claude/skills/review2/references/verify.md` —
   the clarification phase (Step 4) and the adversarial verify pass (Step 5). An
   envelope with no questions, no surviving Critical/High and no hypotheses never
   reaches either, and then this file is not read at all.

## Step 2 — Escalation check (one line, then move on)

Quick is one reading pass. Say so when the diff has outgrown it — the author
decides, the review still runs to completion either way. Two sources of trigger:

- **Counted — binding.** `escalation_auto` in `init`'s summary: more than 20
  source files, a migration path. Never re-judge or drop a reason it lists
  ([ADR-034](../../docs/adr/adr-034-review2-escalation-trigger-computed-by-init.md)).
- **Judged — yours, from the names Step 1 gathered.** The diff touches auth,
  payments, access control or crypto, or spans 3+ modules whose interaction you
  cannot hold in one pass. A path cannot tell these apart, so nothing checks them
  but you.

Either fired → `decisions.json` → `escalation`: `Одного прохода мало для этого diff —
рекомендую /review2-full deep <scope>. Причина: <trigger>.`, every `escalation_auto`
reason pasted verbatim among the triggers. Only counted reasons and no judged one →
you may leave `escalation` out: `render` builds the same line from them, and
appends to your line any counted reason missing from it. `render` puts the line on
the receipt and in the Sanity Check. Never silently degrade coverage instead of
saying this. What escalation buys: `~/.claude/CLAUDE.md` §Code review.

**The second finder follows from the same check**
([ADR-031](../../docs/adr/adr-031-quick-review-runs-code-review-as-second-finder.md)):
the built-in `/code-review` runs in Step 3 when either source fired AND the arguments
carry no `prev` token. Otherwise its `decisions.json` record is `skipped` with the
reason verbatim — `нет триггера эскалации` or `повторный прогон с prev`; `render`
checks the reason against the run (`report.md` §`decisions.json`). A `prev`
token marks a re-review round, which chases Critical/High; a second wide finder
there only feeds the loop new Medium/Low. A previous report `init` found on its own
does not count — the first round of `/orchestrate-plan` finds one too.

**The run widens its hypotheses under three conditions at once**
([ADR-070](../../docs/adr/adr-070-quick-review-widens-hypotheses-on-spec-and-escalation.md)):
`init`'s summary has a non-empty `spec_packages`, either source above fired, and the
arguments carry no `prev` token. Then the ceiling on requirement hypotheses is deep's
12 instead of 6, and a separate extractor writes them (Step 3). Nothing is asked or
announced: the receipt's `Гипотезы:` line says it happened and why. `render` derives the
same verdict from the run, so a trigger only you judged must be in `escalation` — left out
of it, the run is an ordinary one and more than 6 is refused.

## Step 3 — Reading pass (one reviewer agent)

One agent reads the diff, extracts the hypotheses and runs the pass; this session
never holds the patch, which every later turn of the session would otherwise
re-read from cache at the strong tier's price. Stages, models and the why:
`~/.claude/docs/subagent-routing.md`; floors and profiles: `scripts/roles.json`.

```
Agent(subagent_type="reviewer", model="sonnet", prompt=<reading prompt>)
```

On `Agent type 'reviewer' not found` — this session started before the profile
existed — re-dispatch per that file's §Fallback. That is still an agent, and
nothing below changes.

Reading prompt, placeholders filled and nothing else added:

````
You run the reading pass of a quick code review and return one envelope.

Scope: {scope key}, base {BASE}. Gather the diff with exactly these commands:
{the resolved scope's commands from common.md §Context, BASE / ref substituted;
for the uncommitted scope also the untracked source files, each to Read in full
as a whole-new-file addition}
Size: {source_files from init's summary} changed source files, tier {tier} — apply common.md §Scale the run to the diff.

Project contract — build it yourself before the pass, per
~/.claude/skills/review2/references/common.md §Project contract: a digest of ≤40
lines from this repo's own rules, test roots and framework-semantics examples
included. You do not load its CLAUDE.md, so Read the files that section names;
repo root {repo root}. Return the digest in the envelope — the agents dispatched
after you get it from there.

Hypotheses — extract them before the pass, per
~/.claude/skills/review2/references/hypotheses.md §Extraction rules. Run data:
{repo root}/{report dir}/.review2-run/run.json (fix_seeds, adr_seeds) and, when present,
.review2-run/prev-report.md next to it. You do not check them; a checker does.
Contract seam: the same run.json → `contract`, when `active`: sibling clone, ref sha, both
surfaces — per hypotheses.md §Extraction rules.

Classes of findings the author switched off: {common.md §Project contract item 9 — each class with its
scope and exceptions, or "none"}. Copy them into the digest: you do not load the rules they come from.

Author's hint for «Что реализовано»: {free text, or "none"}

Read first: ~/.claude/skills/review2/references/common.md §What counts as a finding,
~/.claude/skills/review2/references/checklists.md items 5–8, and the finding
fields in ~/.claude/skills/review2/references/report.md §Finding fields.

PASS — cover all categories:
1. Bugs & Logic Errors — potential bugs, race conditions, null/undefined issues, incorrect logic
2. Performance — inefficient code, unnecessary allocations, missing optimizations
3. Best Practices Violations — SOLID, DRY, clean code principles, framework idioms
4. Security — injection, hardcoded secrets, missing validation; every finding of this category carries "security": true
5. Comment hygiene — checklists.md item 5, including its "What NOT to touch" exclusions
6. Test quality — checklists.md item 6: patterns A..I, plus its list of what is not a false positive
7. Knowledge capture & docs value — checklists.md item 7 in full: 7a (knowledge with no home,
   gate + cap of 3 + docs Grep), 7b (docs written inside the diff), 7c (docs drift)
8. Orphan declarations — checklists.md item 8: the grep run backwards, with its false-positive list

Per issue: the finding fields of report.md — file:line and every other site, a clear
explanation, a short code example of the improvement; at Critical/High also conditions,
why_tests_miss and recheck (a command that shows it). Mark "semantics": true when the
claim depends on how the framework executes the code. Focus on the 10 most impactful;
minor issues go in without `example`. Item 7 findings never take a slot from the 10:
7a/7b go to `knowledge` under the cap of 3, 7c to `drift`, uncapped.

«Что сделано хорошо» never says a finding was fixed: a claim of a fix is a hypothesis,
and the previous report's praise of its own fix is exactly what a hypothesis re-checks.

SELF-REFUTATION — for EVERY Critical/High candidate, re-open the actual file and try
to refute your own claim, not to confirm it. The diff is a keyhole: the "missing"
guard, the caller, the test, the default value usually live outside the hunk.
Targets, in order: does the guard exist elsewhere in the file; is the path reachable
at all; is the input already validated upstream; does a test already pin this
behavior. Drop only what you positively refuted. An ambiguous candidate stays — an
independent skeptic reads it next, and dropping it here on the same bias would
filter it twice in one direction. Run the sibling grep from «What counts as a
finding» in the same pass, so the candidate carries every site it applies to. For
7a the verification is the docs Grep, not a file re-read.

QUESTIONS — you cannot ask the author. Where a Critical/High candidate's existence,
severity or fix depends on something only the author knows, keep the candidate and
put the question in `questions`: at most 4, 2–4 concrete options each, the question
naming the candidate. Asking is the dispatching session's phase, not yours — do not
read its contract.

Write every text field in Russian; identifiers, paths and technical terms stay in
latin script. They land in the report verbatim. Before writing them, Grep `^### ` in
~/.claude/rules/response-style.md for the line numbers and Read only its §Register,
§Terminology and §Syntax, with `offset` and `limit`.

Final message — this envelope and nothing after it:
```json
{
  "status": "done" | "partial",
  "digest": "the ≤40-line project contract you built, verbatim",
  "files_reviewed": 14,
  "implemented": ["3-8 bullets: what this diff builds and why, not a changelog"],
  "good": ["what the diff does well, worth keeping through the fixes"],
  "hypotheses": [
    {"id": "H1", "statement": "...", "source": "spec:FR-009", "agreed": true, "security": true,
     "start_files": ["routes/internal.php"]},
    {"id": "H2", "statement": "...", "source": "prev-finding:3", "agreed": false, "security": false,
     "start_files": ["app/Reports/Payroll.php"], "recheck": "...",
     "runtime": false, "artifact": "docblock of Payroll::termsMoney()"},
    {"id": "H3", "statement": "...", "source": "prev-finding:1", "agreed": false, "security": true,
     "start_files": ["specs/043-x/checklists/security.md"], "recheck": "...",
     "runtime": false, "artifact": "CHK017 and its Notes in checklists/security.md",
     "decided": "specs/043-x/checklists/security.md:65"}
  ],
  "test_roots": ["tests/Feature"],
  "candidates": [
    {"id": "C1", "severity": "Critical|High|Medium|Low", "category": "1-8",
     "file": "app/X.php", "line": 42, "sites": ["app/Y.php:17"],
     "issue": "...", "fix": "...", "example": "...",
     "conditions": "...", "why_tests_miss": "...", "recheck": "...",
     "semantics": false, "security": false,
     "self_refutation": "checked app/X.php:30-60, guard absent"}
  ],
  "knowledge": [{"item": "7a|7b", "what": "...", "home": "...", "sentence": "...", "grep": "..."}],
  "drift": [{"doc": "path:line", "says": "...", "must_say": "...", "form": "...", "cause": "..."}],
  "edge_cases": ["an input or state the tests should cover"],
  "questions": [{"question": "...", "options": ["...", "..."], "affects": ["C1"]}],
  "pre_existing": [{"site": "app/Old.php:42", "issue": "...", "why": "..."}],
  "coverage": "which categories were covered, which were not and why"
}
```
`status: "partial"` when you could not cover the whole diff. `pre_existing` is optional: only what
common.md §What counts as a finding admits to it.
````

Save the agent's final message as `.review2-run/envelopes/reader-1.json`, as returned
(`report.md` §Run directory).

Copy the envelope with a script from the agent's transcript into the run directory, and never retype it:
`python3 ~/.claude/skills/review2/scripts/review_run.py envelope --report <the path init got> --name reader-1 --from <the output_file the Agent call returned>`.
A retyped envelope costs the session as much context as the reader's whole answer, every round, and
exit 2 means the answer does not parse — it goes back to the agent. Checkers and skeptics are saved
the same way; only `code-review-1.json` is composed by the session.

**Extractor — in the same message as the reader**, when Step 2 widened the run:

```
Agent(subagent_type="reviewer", model="sonnet", prompt=<the extractor prompt of hypotheses.md, its quick variant>)
```

The reader's prompt then carries, in place of its «Hypotheses» and «Contract seam» lines:
`Hypotheses — a separate extractor writes them in this run: return "hypotheses": [], and still return test_roots.`
Save its answer as `extractor-1.json`, like the reader's, and wait for both before Step 4; its
hypotheses, numbered `E1…`, are the run's, and the second finder's stay `H1…`. No
result or one that does not parse → re-dispatch once, then run its prompt yourself and save your
own envelope: without one `render` refuses the run, because the fix hypotheses are in it too.

**Second finder — in the same message as the reader**, when Step 2 says it runs:

```
Skill("code-review", "high <target>")
```

| Scope | `<target>` |
|---|---|
| `branch` | `<BASE>...HEAD` |
| `since <ref>` | `<ref>..HEAD` |
| `uncommitted` | `git diff HEAD plus untracked files` |
| `staged` | `git diff --cached` |

The target is always explicit: left to itself the built-in skill reviews
`@{upstream}` or `main` plus a dirty working tree, which is another diff whenever the
branch was created `--no-track` or its base is `staging`. The level is always
explicit too — without it the skill reuses the level the user typed last. Nothing
else goes into the arguments: no digest, no hypotheses, no spec, no author's hint,
and no `--max-findings` — that choice is sticky and the author's own, so the bound
on what reaches a checker is `render`'s (`hypotheses.md` §Limits).
Its findings differed from the reader's because it read the diff without them.

It runs forked in the background, and its result arrives as a task notification:
prose plus a JSON array of `{file, line, summary, failure_scenario}`. Wait for both
it and the reader before Step 4. Then, still without opening a file:

1. Copy the array into `.review2-run/envelopes/code-review-1.json` verbatim as
   `items`, ids `CR1…CRn` in returned order (`report.md` §Run directory). **Take it from
   the agent's last message, never from the notification**, which can carry only part of
   it without saying so: a script parses the
   last assistant message with a ```` ```json ```` block in the notification's
   `output-file` and prints the ids, never the transcript. A result the Skill call
   returned inline has no such file and is taken as returned.
2. **Merge.** An item describing the same defect as a reader candidate, at its file or
   one of its `sites`, goes into `decisions.json` → `dedupe` as
   `{"keep": "reader-1:C<k>", "merged": ["code-review-1:CR<n>"]}`. Judge from the two
   envelopes' text. In doubt the item is unique: a duplicate costs one checker slot,
   a wrong merge loses the finding.
3. **Every other item becomes a hypothesis** — `hypotheses.md` §Extraction rules,
   the session's sixth source — written into the same envelope's `hypotheses`.

The record is `{"role": "code-review", "status": "dispatched", "dispatches":
[{"model": "builtin", "profile": "builtin", "returned": true}]}`. It is `failed` with
the reason verbatim when the Skill call is refused or the skill is unknown
(`скилл недоступен`), when the notification brings no result or reports the agent
stopped (`агент не вернул результат`), or when the result holds no parseable JSON
array (`результат не разбирается`). A failed second finder never stops the review:
the run renders without it and the receipt says why.

**Reading inline — the fallback.** `status: "partial"`, an envelope that does not
parse, or no result at all → run the reading prompt yourself, on the session
model, save your own envelope as `reader-1.json`, and set `decisions.json` →
`inline_reader` to `partial`, `unparseable envelope` or `no result`; the receipt
then carries `Чтение: inline (reader: <reason>)`. The patch then enters this
session, which is exactly why this is a fallback and why the receipt says so.

## Step 4 — Clarification

Ask the envelope's `questions` through the clarification phase of `verify.md` —
its limits, its option rules, and its handling of answers and of a cancelled
question all apply. No questions → skip silently. An answer that eliminates a
candidate gives it the fate `eliminated_by_author`; one that changes severity
re-grades it before Step 5 picks the survivors.

## Step 5 — Hypothesis checkers and the Adversarial verify pass (conditional)

Two waves, each spawned in ONE message (`verify.md` §Waiting on the skeptics):

1. **Checkers and skeptics on findings.** One checker per ≤ 2 hypotheses on the
   checker prompt of `hypotheses.md` — every fix hypothesis, plus 6 others (12 in a
   widened run), security first, ADRs within their share, plus at most 10 `code-review:`
   hypotheses under their own ceiling, plus at most 4 `contract:` hypotheses
   (`hypotheses.md` §Limits); the rest stay unsent and `render` lists them as
   unchecked. Count per source before dispatching — at most 3 `adr:` (6 widened), even
   when the 6 are not filled: the agent lists hypotheses over the limit too, and
   `render` refuses the surplus only after its checkers are paid for. The number is a
   floor as well: fewer sent than fit is refused, however many fix hypotheses there are.
   A checker given a hypothesis with `sibling_files` also gets the
   sibling line of its prompt, filled from `run.json` → `contract`. In
   the same message, skeptics on the reader's surviving Critical/High (`verify.md`,
   cap **4** groups). The `{digest}` of both prompts is the one the envelope carries.
2. **Skeptics on BROKEN.** After the last checker returned, every BROKEN verdict
   goes to a skeptic with the checker's evidence (`verify.md`).

Save every report as `checker-<n>.json` / `skeptic-<n>.json` as it arrives, through `review_run.py envelope` (Step 3).
REFUTED demotes, never deletes — into «Что здесь НЕ проблема»; why: `verify.md`
§Verdicts.

**No hypotheses and no surviving Critical/High → no agents, no cost.** That is the
expected outcome on a small clean diff without a spec package, and the
verification line says so rather than going missing.

## Step 6 — Output

Write `.review2-run/decisions.json` per `report.md` §`decisions.json`: one record
for `reader`, one for `code-review` (dispatched, skipped or failed — always, since
`render` refuses an escalation without it), one for `extractor` in a widened run, one for
`checker` and one for `skeptic` when they ran, a fate for every candidate — the reader's and any replacement a
skeptic named — the `dedupe` entries of the merge, and the escalation and inline
lines when they fired. Then run `render` and relay its
output exactly as `report.md` §Render and the receipt says: the receipt on
success, the refusal line on failure, nothing else of the report in chat.

A refusal about the `code-review` record, the extractor or unsent hypotheses (`report.md`
§Render) is fixed in this run, never relayed as the result: `…а эскалация сработала…` → dispatch
`Skill("code-review", "high <target>")` now (Step 3's target), give its items their fates,
record `dispatched`, and run `render` again; `…а prev не передан явно` → record the reason
the run's facts support; `…запусти extractor…` → dispatch it now, then checkers for its
hypotheses from `E1` on: they replace the reader's, whose verdicts close none of them, while
the second finder's keep their ids and verdicts. Relayed instead, it stops `/orchestrate-plan` with `REVIEW_RENDER_FAILED`.

**Assembled, not re-checked.** This session does not re-open files, re-run
`git diff` or Grep the repo to confirm what an envelope claims — not for a
doc-drift item, not for a Low, not to be sure. The reader already ran the
self-refutation, every Critical/High and every BROKEN is checked by an
independent skeptic in Step 5, and every hypothesis by a checker; those passes
are the verification this skill has. A single Read under a repo's `docs/` can
pull that repo's nested `CLAUDE.md` into the session
(`~/.claude/docs/subagent-routing.md` §Measurements). A claim you genuinely
cannot accept from an envelope goes back to an agent: re-dispatch it, or say so
in `coverage_line`. It never becomes a Read here.
