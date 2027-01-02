---
name: review2-full
description: "Multi-agent code review — the heavy half of /review2. `deep` (default) = the category finder fan-out plus hypotheses from the agreed requirements and the previous report's fixes, each checked by a strong-model checker, then the adversarial verify pass; `final` = architecture/design polish (7 agents + DEBATE + verify). Scope keys combine with either: (empty)=uncommitted (auto-falls back to vs base when the tree is clean), `branch`=vs base, `staged`=staged only, `since <ref>`=commits after ref; `prev <path>`=the previous report whose fixes deep re-checks. The report is rendered by a script from the agents' envelopes, in Russian, into a dated markdown file under the repo's scratch docs folder; the chat gets only a short receipt (path + severity counts). User-invoked only — /review2 names this command when its argument asks for a mode."
disable-model-invocation: true
allowed-tools: Bash, Read, Write, Grep, Glob, Agent, AskUserQuestion
---

Act as a Senior developer and perform a tough but constructive code review.

**Arguments:** "$ARGUMENTS"

## Step 0 — Mode and scope

Two independent axes, both read by the token rule of `common.md` §Scope:

- **Mode** — `deep` (default when neither keyword is present) or `final`.
  `final` wins if both tokens appear.
- **Scope** — _(empty)_ / `branch` / `staged` / `since <ref>`, resolved by the shared scope table;
  `prev <path>` combines with any of them.

So `deep branch`, `final staged`, `deep since <sha>`, a bare `branch` (= deep on the branch diff) and
a bare _(empty)_ (= deep on the uncommitted diff) are all valid. Free text beyond
those keywords is a hint for the «Что реализовано» section.

`deep` answers "what is BROKEN", `final` answers "what is DESIGNED WORSE THAN IT
COULD BE" and does not duplicate deep's bug-hunting, security, perf or
test-quality. For a single-pass review with no finder fan-out, `/review2` is the
skill; this one always fans out.

## Step 1 — Shared contract, read in this order

Six files hold what both review skills share. This skill keeps no second copy
of anything in them, and the order is load-bearing: an empty diff must cost one
file and zero agents.

1. **Now:** `~/.claude/skills/review2/references/common.md` — base-branch
   detection, the scope table, `prev`, the auto-fallback, the diff-size tiers, the
   **project-contract pre-flight** (its ≤40-line digest is what every agent
   prompt carries; deep and final build it here, because 12–14 agents receive it)
   and the admissibility rules («What counts as a finding»). Resolve the scope,
   gather the diff, then run the pre-flight (it informs the review, not the diff
   collection).
   **Empty diff → print «Нет изменений для review» and stop: no agents, no
   further reads, no pre-flight, no `init`, no report file.**
2. **After the gate:** `~/.claude/skills/review2/references/report.md` — the
   report path `init` needs, the finding fields every finder returns, and later
   `decisions.json` and `render`. Then run `init` (`common.md` §Start the run), in deep with
   `--hypothesis-contract`.
3. **After the gate:** `~/.claude/skills/review2/references/checklists.md` —
   canonical items 5–8. Deep's Agent 7 ← item 5, Agent 8 ← item 6, Agent 12 ←
   item 7 without 7c, Agent 2 ← 7c, Agent 10 ← item 8; final's Agent F7 ← the
   whole of item 7. Paste the cited item into the agent prompt **verbatim**,
   exclusions included; "item 7 without 7c" still carries item 7's preamble,
   §Constitution authority and «Criticality for item 7».
4. **Deep only, before wave 1:** `~/.claude/skills/review2/references/hypotheses.md`
   — the extractor prompt (wave 1) and the checker prompt (wave 2).
5. **Before the clarification phase (Step 3):**
   `~/.claude/skills/review2/references/verify.md` — when to ask the author and
   how, then the skeptic protocol, the prompt and the verdict table. Canonical
   there and shared with quick; the deep/final settings on top of it are listed
   under «Adversarial verify pass» below.
6. Routing data — `~/.claude/skills/review2/scripts/roles.json` — is read by the
   script, not by this session: `shard`, `check` and `render` apply it.

## Step 2 — Floor rule (before dispatch)

A full finder fan-out plus a verify pass costs the same on three changed lines as on
twenty files. If `init`'s `source_files` is **≤ 2 AND the diff has < 50 changed
lines**, run a reduced set instead (`null` — `init` ran without the path list —
never opens this gate):

- **deep** → Agent 1 (Bug Hunter), Agent 6 (Security), Agent 10 (Blast Radius +
  item 8), Agent 12 (Knowledge), and the extractor with its checkers — the
  hypotheses are what the mode is for on a small diff too. In reduced mode
  Agent 12 also carries item 7c, since Agent 2 is not running.
- **final** → F1 (Boundaries), F2 (API Design), F4 (Simplification), F7
  (Knowledge). No DEBATE without F3; say so rather than faking one.

Every role left out is still recorded — `skipped`, reason `floor rule: N файлов / M строк`,
and the files it would have read — so `render` lists it under «Не запускались»; a role
with no record refuses the report. The adversarial verify pass still runs — with few
findings it is nearly free. `decisions.json` → `floor_line`: `Floor: N файлов / M строк —
сокращённый набор агентов (<list>), остальные не запускались.`

Above the floor, run the full pipeline as written below.

## Step 3 — Clarification (before dispatch)

Run the clarification phase of `verify.md` now, on the candidates this session
forms from the diff and the digest — the finders do not exist yet, and an answer
has to reach every one of them. Its trigger, limits and option rules all apply;
no candidate whose existence, severity or fix turns on an answer → skip silently.
The answers go into the common instructions block (below) of every agent.

## Step 4 — Dispatch and waiting (both modes)

The waiting rules are canonical in `review2/references/verify.md`
(«Waiting on the skeptics») and hold verbatim here. The run goes in waves, each wave ONE message:

| Wave | deep | final |
|---|---|---|
| 1 | the extractor + every finder group | F1–F7 |
| 2 | the hypothesis checkers + skeptics on the finders' surviving Critical/High | skeptics on the Critical/High that passed the self-check (Step F3) |
| 3 | skeptics on BROKEN verdicts | — |

- **One message per wave, every agent in it.** Spawning a wave across several
  turns serialises the fan-out and pays the latency the mode exists to avoid. A
  wave starts only when the last report of the previous one is in: a checker needs
  the extractor's hypotheses, a skeptic on BROKEN needs the checker's evidence.
- **Groups come from the script.** `source_files` over 20 (the `common.md`
  tier), write the diff's file list once and cut each role's groups with
  `python3 ~/.claude/skills/review2/scripts/review_run.py shard --role <role> --files-from <list>`
  — by module, at most 20 files a group, at most 5 groups, past 100 files the
  groups grow instead of multiplying (`scripts/roles.json`). Each group gets the
  same common block, digest and answers. Agent 12 / F7 read `docs/` rather than
  the code and stay one agent; in deep, 7c then leaves every Agent 2 group and goes
  to that one Agent 12, as under the floor rule — N groups would otherwise grep the
  same docs N times.
- **Every report is saved as it arrives**, copied by the script and never retyped:
  `python3 ~/.claude/skills/review2/scripts/review_run.py envelope --report <the path init got> --name <role>-<n> --from <the output_file the Agent call returned>`
  — `<role>` the key of `roles.json` in the agent's heading below, `<n>` its group
  number. It writes `.review2-run/envelopes/<role>-<n>.json` (`report.md` §Run
  directory); exit 2 means the answer does not parse, and it goes back to the agent.
  Its output ends with the ids under the confidence bar, when there are any
  (§Confidence thresholds).
- **Aggregation starts at the last report, not the first.** Dedupe is a
  cross-agent operation: run it on a partial set and the corroboration signal
  («two agents independently found this») is decided by arrival order.
- **A missing finder is a hole in coverage, not an unverified finding.** When a
  skeptic goes missing its findings stay without a verdict and the report still
  stands; when a finder goes missing, its whole category was never looked at.
  Record its dispatch with `returned: false`: `render` names the silent agent and
  its files under «Не покрыто», so the other reports never read as full coverage.
  A finder that did return but names files or checks in `uncovered` lands there too,
  from its envelope; nothing is recorded by hand.

## Deep Review (`deep`, or no mode token)

Wave 1 launches the **extractor** and **12 finder agents**, each finder specialized in one aspect.

The extractor turns the agreed requirements and the previous report's fixes into hypotheses —
its prompt is in `hypotheses.md` §Extractor prompt, and its run data includes `run.json` →
`contract`, the FE↔BE seam when `active` (`common.md` §Contract sibling). Wave 2 sends one checker
per ≤ 2 of them on the checker prompt there: every fix hypothesis, plus 12 others, security
first, ADRs within their share, plus at most 8 `contract:` hypotheses (`hypotheses.md` §Limits);
the rest stay unsent and `render` lists them as unchecked. The 12 is a floor as well as a ceiling:
fewer sent than fit is refused, and the refusal is repaired in the run (`report.md` §Render). A checker given a hypothesis with
`sibling_files` also gets the sibling line of its prompt, filled from `run.json` → `contract`.
A category finder reads a declaration and judges it; the checker is told to follow the runtime path into the framework, which is where the
defects the finders all missed were decided (ADR-001, linked from `hypotheses.md`).

Every agent runs on the `reviewer` profile, which omits the CLAUDE.md chain — the digest in its
prompt stands in for it (`~/.claude/docs/subagent-routing.md`); model floors: `scripts/roles.json`:

```
Agent(subagent_type="reviewer", model="sonnet", prompt=<common instructions + digest + answers + specialization>)
```

On `Agent type 'reviewer' not found` — a session opened before the profile existed — re-dispatch per that file's §Fallback.

### Common instructions for ALL agents

Every finder prompt is assembled as: this block + the project-contract digest
(pre-flight) + the clarification answers, if any + that agent's specialization.
The digest goes in as text — never hand an agent the raw rule file, the
project-local checklist, or a shared `review2/references/` file to read for
itself; N agents re-reading the same 40 KB is the whole cost of the fan-out. The
one exception is `report.md` §Finding fields, whose table and criticality levels are pasted below.

````
Before starting analysis:
1. The project-contract digest below is authoritative: stack, paradigm, layering
   rule, shared surface, docs layout, test roots. Do NOT re-derive it — no
   re-reading of CLAUDE.md or the manifest. Open a linked doc only when a finding
   turns on its exact wording, and cite the line you read.
2. Before reporting a Critical/High, grep the rest of your scope for the same
   shape (sibling function, twin handler, the other half of a pair) and put ALL
   the sites into that one finding. One finding, every site — a finding naming
   one of three gets one of three fixed.
3. Return every issue with these fields:
{the «Finding fields» table of report.md and the criticality levels below it, verbatim}
   conditions, why_tests_miss and recheck are mandatory at Critical/High — a
   finding without them is refused by the report. Mark semantics: true when the
   claim depends on how the framework executes the code; where the digest lists
   framework-semantics examples, those are the places to check.

Only return issues you are genuinely confident about.

VERIFY BEFORE REPORTING: the diff is a keyhole view. Before reporting any
finding, Read the actual file (and Grep for the symbol if the claim is
"X is missing / never called / not handled") — the guard, definition, or
test you think is absent often lives outside the hunk. A claim you did
not check against the full file gets confidence <= 40.

LANGUAGE: write every text field in Russian; identifiers, paths and technical
terms stay in latin script. They land in the report verbatim. Before writing
them, Grep `^### ` in ~/.claude/rules/response-style.md for the line numbers and Read
only its §Register, §Terminology and §Syntax, with `offset` and `limit`.

Final message — this envelope and nothing after it (empty arrays are valid).
`uncovered` lists, one string each, every file of your scope you did not read and
every check of your specialization you did not run, with the reason. `pre_existing` is
optional and never a finding: a defect that was there before this diff and that the diff
did not make worse, Critical or High by the levels above, which you met on the way. Do not
look for one; at most 3; none of a class the digest lists as switched off:
```json
{"findings": [{"id": "B1", "severity": "High", "confidence": 80, "file": "...", "line": 1, "sites": [], "issue": "...", "fix": "...", "conditions": "...", "why_tests_miss": "...", "recheck": "...", "semantics": false, "security": false}],
 "knowledge": [{"item": "7a|7b", "what": "...", "home": "...", "sentence": "...", "grep": "..."}],
 "drift": [{"doc": "path:line", "says": "...", "must_say": "...", "form": "...", "cause": "..."}],
 "uncovered": ["app/Big.php — ..."],
 "pre_existing": [{"site": "app/Old.php:42", "issue": "what is wrong", "why": "why it is serious"}]}
```
````

### Confidence thresholds

The bars of deep and final are `THRESHOLDS` in `review2/scripts/review_run.py`, by mode and
severity (the levels: `review2/references/report.md` §Finding fields), and `render` applies
them. The session does two things about a finding under its bar: sends it to no skeptic — the
`envelope` command names such ids as it saves each report — and gives it no fate. `render`
cuts it and names it in «Покрытие» with its file, severity, confidence and claim; past a few
in one file it counts the rest, and the report's `.json` holds them all. A grade the skeptic or
the author changed is measured against the bar of the new grade.

A merged defect is measured, and shown, by the highest confidence among its copies. So when
any copy clears the bar, the kept id goes to a skeptic and gets a fate, even if `envelope`
named that id.

Rows made from hypotheses are exempt: the checker's confidence goes into the Confidence
column, and their filter is the skeptic's verdict (`verify.md` §Verdicts). A finding flagged
`unconfirmed-by-author` is not: its bar reads the confidence it had before the flag's cap.

### Agent 1: Bug Hunter (`bug-hunter`)
Focus: logic errors, race conditions, null/undefined, off-by-one, incorrect comparisons, data loss risks.
Check git blame for recently changed lines — is this a regression?

### Agent 2: Architecture & Design (`architecture`)
Focus: SOLID violations, coupling, cohesion, abstraction leaks, missing encapsulation, god objects/functions, layering violations.
Read surrounding code for context on established patterns. Verify FSD layer import rules if applicable.

Additional focus — **docs drift**: run item 7c of `checklists.md` (the canonical copy — paste it verbatim into the agent prompt, including the three shapes and the file:line requirement). Findings go to the envelope's `drift`, not into this agent's own findings.

### Agent 3: Silent Failure Hunter (`silent-failure`)
Focus: empty catch blocks, swallowed errors, catch-all handlers hiding unrelated errors, fallback logic that masks problems, missing error logging, optional chaining that silently skips operations, retry without user feedback.

### Agent 4: Component & Data Contracts (`contracts`)
Adapt focus to the stack the digest names:

**For JS/TS frontend (Vue, React, etc.):**
- Props without type/required/validator definitions
- Emits without declaration or documentation
- Reactive state mutated from unexpected places
- Missing prop defaults for non-required props
- Component API surface too broad (too many props/emits)

**For typed backends (TS, Java, Go, etc.):**
- Anemic types with no behavior, mutable internals exposure
- Missing constructor validation, invariants enforced only by documentation
- Inconsistent mutation guards

### Agent 5: Test Coverage Analyzer (`test-coverage`)
Focus: untested error paths, missing edge case coverage, tests coupled to implementation (not behavior), missing negative test cases, critical business logic without tests.
For each gap, name in `issue` the regression it would let through.

### Agent 6: Security (`security`)
Focus: injection vectors (SQL, command, XSS), hardcoded secrets, missing input validation and authorization checks, insecure crypto, timing attacks, mass assignment, path traversal, SSRF, unsafe deserialization, sensitive data in logs/responses.
Every finding of this role is a security finding: `render` labels its row `[security]`, and `orchestrate-plan` stops on a Critical/High one before its fix loop.

### Agent 7: Comment Hygiene (`comment-hygiene`)

Pass the agent the FULL comment-hygiene checklist — item 5 of `checklists.md` (the canonical copy — paste it verbatim into the agent prompt, including the "What NOT to touch" exclusions).

### Agent 8: Test Quality Hunter (`test-quality`)

Pass the agent item 6 of `checklists.md` verbatim (Step 1) — patterns A..I and
its not-a-false-positive list. Additional checks on top of it:

- For each test file in the diff, identify the subject under test, then
  ask: "what regression does this assertion catch?". If the answer is
  "updating the mock will break it" or "changing the constant literal
  will break it" — flag.
- Mock-lines / assert-lines ratio. If mock setup is 3x+ longer than
  assertions, the test most likely verifies mock infrastructure, not
  the subject.
- Negative path: if the subject has an error / fallback / validation /
  abort branch, at least one test must cover it. Otherwise the
  coverage % is misleading.
- Behavior vs implementation: a test must survive a refactor that keeps
  behavior (rename a private method, swap an internal representation).
  If it rewrites on every refactor, it's tied to implementation.

In `fix`, describe **what the real test should assert**, not "delete the
test". Deletion is a last resort; usually the test needs to be rewritten
to a meaningful assertion.

Criticality: a missing test, an uncovered error or edge path included, is graded
by the levels in the common instructions. What they do not name:
- **Medium** — tautology / mock-it-all / assert-framework — taking a
  slot without value
- **Low** — snapshot padding, forgotten `it.skip` / `xit` cleanup

### Agent 9: Performance (`performance`)
Focus: N+1 queries, missing eager loading, unnecessary allocations, O(n^2) where O(n) possible, queries inside loops, missing index hints, redundant network round-trips, oversized payloads, missing memoization of expensive repeated work, blocking calls on hot paths.

### Agent 10: Blast Radius / Ripple (`blast-radius`)
The diff is locally correct — what does it break OUTSIDE the diff? Grep the codebase for every consumer of what changed:

- Changed/renamed public symbols (functions, methods, classes, exports) — call sites not in the diff still using the old signature/semantics.
- Changed config keys, env vars, feature flags, route names, event names, queue names — consumers and infra (deploy configs, cron) not updated.
- DB schema migrations vs models/serializers/fixtures — a column changed in the migration but a model, factory, or raw query still references the old shape.
- API wire-shape changes (response fields, status codes, OpenAPI schema) vs known consumers; contract drift between generated docs and actual responses.
- Changed constants/enums — exhaustive switches/matches elsewhere that silently miss the new case.

Every finding MUST name the concrete out-of-diff file:line that breaks — "might affect callers" without a located caller is not a finding.

This agent also owns the **reverse direction** — item 8 of `checklists.md` (orphan declarations), the same grep run backwards: a symbol the diff leaves declared with nobody left reading it. Paste that item into the agent prompt verbatim, including its false-positive list; forward and reverse are one grep over the same call graph, and splitting them across two agents pays for it twice.

### Agent 11: Concurrency & Idempotency (`concurrency`)
Focus: race conditions and TOCTOU (check-then-act on shared state), missing/wrong transaction boundaries, events/side-effects dispatched inside transactions, non-idempotent queue jobs and retry handlers (double-charge, double-send on redelivery), missing locks or lock scope too narrow/wide, cache stampede, deadlock-prone lock ordering, async/await misuse (unawaited promises, parallel writes to shared state), signal/shutdown handling mid-operation.

### Agent 12: Knowledge Capture & Docs (`knowledge`)

Pass the agent item 7 of `checklists.md` without 7c, verbatim (Step 1) — the home mapping table, the three-part gate, the cap of 3 and the docs-Grep rule included.

Item 7c (drift) belongs to Agent 2, which already reads the docs for its layering work — two agents grepping the same documents is waste, and both reporting the same drift is a dedupe problem in aggregation. Two exceptions paste 7c here too: the floor rule (Agent 2 not dispatched) and Step 4's grouping (Agent 2 split into groups).

Its entries go to the envelope's `knowledge` (and `drift` when it carries 7c), never to `findings` — except code that conflicts with a fixed rule (`checklists.md` §Constitution authority), which is a finding.

### Aggregation

After the last report of the last wave is in:
- **Dedupe** issues found by multiple agents into `decisions.json` → `dedupe` (keep the most actionable `fix`; two agents independently reporting the same issue is corroboration — the kept finding still goes through the verify pass)
- **Threshold** — `render` applies it; a finding under its bar gets no skeptic and no fate from you (§Confidence thresholds)
- **Adversarial verify pass** (see next section) on every surviving Critical/High and every BROKEN verdict
- **Fates** for every other candidate, then `decisions.json` and `render` per `review2/references/report.md`

### Adversarial verify pass (deep and final modes, mandatory)

The protocol is canonical in `review2/references/verify.md` («Adversarial verify
pass») and shared with quick — read it there.
What deep and final contribute on top:

- The pass runs on the Critical/High findings **that clear their confidence bar** (in
  final, also the self-check of Step F3), and
  Critical has the lowest bar on purpose: it is only safe because everything above it
  is then attacked.
- Cap 8 skeptic groups per wave (quick's is 4).
- **REFUTED demotes, as in quick** — the fate `not_a_problem`, shown with the skeptic's
  evidence. The finders are one model with correlated errors, so their agreement is not
  the safety net deleting a refuted finding assumed (`verify.md` §Verdicts).
- Exemptions (item 7, DEBATE) and Medium/Low skipping: as stated in `verify.md`.

## Final Review (`final` token) — Architecture & Design Polish

High-altitude pass for code where basic bugs are already cleaned up. **Not a bug
hunt** — it asks what a senior architect / staff engineer would rebuild on
seeing this code, and what becomes expensive to change in six months. Final has no
hypotheses.

### Step F0: Architectural contract

Detected by the common pre-flight («Project contract» in `common.md`) — do **not**
re-derive it here. Final adds exactly two things on top of the digest:

1. **Anemic vs rich domain.** For a backend paradigm, establish whether entities
   carry behavior or are data-bags. F5 needs it; no other mode does.
2. **An undocumented paradigm is itself a finding.** If the pre-flight had to
   infer the contract, hand that to Agent F7 as a ready 7a candidate — a named
   home (a CLAUDE.md section or an ADR) and the one sentence that goes in it, not
   a free-floating remark at the top of the report. `decisions.json` →
   `contract_line` then reads «Не зафиксирован — см. Знания без дома», and every
   boundary finding stays marked **inferred** so the author can push back.

Otherwise `contract_line` is one line: the detected paradigm and its source, e.g.
«FSD, source: CLAUDE.md:42».

### Step F1: Gather diff + architectural context

1. Resolve the base diff per the scope table in `common.md` (uncommitted / branch / staged / since).
2. For each touched file, gather surrounding context (DO NOT review these
   neighbours — they are READ-ONLY context for the agents):
   - The slice's / module's public `index.ts` / barrel / `__init__.py` / package file.
   - 1 level of siblings inside the same slice/module.
   - If diff touches an interface / abstract class / port → read at least one
     implementation.
   - If diff touches a use-case / service / handler → read 1 caller.
3. Hard cap: **15 additional files** of context. If `init`'s `source_files` is
   over 20 (the `common.md` tier), prioritise
   load-bearing ones (interfaces, public APIs, domain models, base classes)
   over leaves.

### Step F2: Launch 7 parallel finder agents (`reviewer` on `sonnet`)

Dispatched exactly as deep's finders — `Agent(subagent_type="reviewer", model="sonnet", …)`, with the same fallback, envelope and grouping. Each F-agent receives:
- the diff,
- the architectural context files,
- the project-contract digest from the pre-flight, plus the two Step F0 additions,
- the common instructions block from the Deep Review section above
  (finding fields, verify-before-reporting, one-finding-every-site, the envelope).
  The confidence thresholds are not in it: `render` applies them.

Dispatch and waiting: Step 4 above.

**Hard constraint passed to every F-agent:**
> Do not propose abstractions "just in case". Every finding is grounded in the
> current diff — in duplication already visible, a switch-by-type already
> growing, a smell already present — never in a hypothetical future. If your
> proposal starts with "someday", "might be needed" or "for the future", drop it
> yourself.

#### Agent F1: Boundaries & Layers (`F1`)

Focus: violated boundaries per the detected paradigm.

- **FSD**: upper-layer importing from lower is OK; lower importing from upper
  is a violation; cross-slice imports inside the same layer are a violation;
  bypassing `index.ts` public API is a violation.
- **DDD**: `domain/` must not know about `infrastructure/` or `interfaces/`;
  `application/` orchestrates but does not own business invariants; entities
  and value objects must not depend on frameworks.
- **Clean / Hexagonal**: inner circles never reference outer; ports owned by
  domain, adapters in infra.
- **MVC / Service Layer**: business logic must not live in controllers;
  controllers must not hit repositories directly.
- **Generic (no paradigm)**: business rules leaking into HTTP/UI/persistence;
  cross-cutting concerns scattered instead of centralised.

Each finding: `file:line`, current import / dependency, what it should be,
which rule of the paradigm is broken.

#### Agent F2: API & Contracts Design (`F2`)

Focus: quality of the **public surface** of modules touched by the diff.

- Surface too wide (functions with 8+ params, 10+ optional props/options).
- Inconsistent signatures across a family (`getUser(id)` vs
  `fetchOrder({id})`); break the principle of least surprise.
- Optional params that must be required (silent footgun) — or required that
  could be defaulted.
- Names that lie: `getX()` that writes, `validate()` that throws instead of
  returning a boolean, `find*()` that creates on miss.
- Boolean params that should be enum/named constants
  (`makeRequest(url, true, true, false)`).
- Returning data via mutated argument instead of return value (unless the
  language idiom requires it).
- Missing builder/factory where the constructor takes 6+ heterogeneous fields.
- Missing or wrong `readonly` / `const` / `final` markers on stable fields.

Each finding: `file:line`, current signature → proposed signature, one-line why.

#### Agent F3: Extensibility & Change Cost (`F3`)

Focus: predict what will be expensive to change in 6 months.

- Hardcoded strategies / `switch`-by-type that is **already visibly growing**
  in this diff (a new branch was added to an existing switch).
- Magic strings / numbers where an enum / union / sealed type belongs.
- Side effects in constructors / setup blocks that make testing or reuse hard.
- Coupling to a specific library at a layer that should hide it (e.g. axios
  type leaking into application layer).
- Inheritance where composition would scale better (already > 2 levels deep
  or already showing diamond / fragile-base symptoms).
- Hidden globals / module-level mutable state that prevents multiple
  instances or parallel tests.
- Missing seams: an extension point is **already needed** by code in the diff
  but isn't there (caller forks behaviour with `if` on a type field).

**Forbidden findings:** proposing an interface, factory, or strategy for a
case with one implementation, no duplication, and no fork in the diff.

#### Agent F4: Simplification & Anti-Overengineering (`F4`)

Counter-weight to F3.

- Wrapper class / wrapper function with a single internal call and no added
  invariant.
- Abstract base class / interface with one implementation and no other
  implementor in sight (and no documented extension contract).
- Factory that always returns one concrete type.
- DI / IoC where a hardcoded dependency would behave identically.
- Dead seams: extension points / hooks / options that nothing in the
  codebase actually uses.
- Over-layered CRUD: controller → service → service → repository → repository
  with no transformation per hop.
- Premature generics: `<T>` that is always `T = User` at every call site.
- Configuration options that have never been set to anything but the default.
- Over-decomposition: a function split into 5 sub-functions each used once,
  total reading cost > original.

Each finding: which construct to remove and what to replace it with.

#### Agent F5: Domain Modeling & Naming (`F5`)

Focus: alignment between the code and the problem domain.

- Anemic domain: data-bag classes/structs in places where invariants clearly
  exist (and are currently enforced in scattered service code).
- Primitive obsession: `string customerId, string orderId, string productId`
  all the same type — and the diff already shows a place where the wrong id
  was passed or could be passed.
- Ubiquitous language violations: technical name where a domain name belongs
  (`UserListService` instead of `Customers`, `process()` instead of
  `placeOrder()`).
- Inconsistent vocabulary across the codebase: `Order` here, `Purchase` there,
  same concept. Flag only if both terms appear in or near the diff.
- Value objects masquerading as DTOs: types with identity + equality semantics
  but treated as bags.
- Domain events / business moments silently buried inside process code
  (an order is fulfilled but no `OrderFulfilled` is raised / logged / emitted).

Each finding: `file:line`, current name/shape, proposed domain-grounded
replacement, one-line why.

#### Agent F6: Operability & Failure Design (`F6`)

Focus: how the new code behaves in production when things go wrong — the design of failure handling, not the hunt for already-swallowed errors (that is deep's Silent Failure Hunter).

- Error taxonomy: are failures distinguishable (typed exceptions / error codes) or one opaque catch-all? Can a caller react differently to "retryable" vs "permanent"?
- Timeouts, retries, backoff on every external call the diff adds — and idempotency of whatever a retry re-executes.
- Degradation paths: when the dependency is down, does the feature fail closed/open deliberately, or by accident?
- Logging with enough context to debug at 3 AM: correlation ids, input keys, the WHY of the failure — not just `log.error(e)`.
- Observability of new paths: can you tell from logs/metrics that the new code ran, and how often it fails?
- Rollout reversibility: can this change be turned off/rolled back without a migration-shaped incident (data written in a new format the old code can't read)?

Each finding: `file:line`, the production scenario where current design hurts, the seam to add.

#### Agent F7: Knowledge Capture & Docs (`F7`)

Pass the agent the FULL checklist — item 7 of `checklists.md` (canonical copy, verbatim — home mapping, three-part gate, cap of 3, docs-Grep rule).

Unlike deep, this agent owns 7c as well — final has no Agent 2 to hand drift to.

In final mode the emphasis shifts to 7a: this pass already asks what becomes expensive in six months, and a decision nobody wrote down is exactly that — the alternative gets re-proposed, the constraint gets re-discovered by breaking it. The architectural contract detected in Step F0 feeds this agent: if the paradigm turned out to be undocumented, that is this agent's finding to file (a CLAUDE.md section or an ADR), not a free-floating remark at the top of the report.

### Step F3: Aggregation + DEBATE

After all 7 F-agents complete:

1. **Deduplicate** into `decisions.json` → `dedupe`: same finding from multiple
   agents → one, keep the most actionable `fix`; `render` takes the highest
   confidence among the copies.

2. **Detect conflicts (DEBATE).** F3 and F4 are designed to disagree. If they
   touch the same area (same file ± 20 lines, or same module):
   - F3 says a seam / extension point / strategy is needed;
   - F4 says that same abstraction is dead weight;
   - Do **NOT** pick a winner. Write one `debate` entry in `decisions.json` with
     both positions and the deciding question — typically "is there already a
     second call site / a second strategy / a second implementation in sight?" —
     and give both findings the fate `debate`: a DEBATE entry is never a table
     row (`report.md` §What stays out of «Сводная таблица»).

3. **Leave the findings under their confidence bar out** — no skeptic and no fate;
   `render` cuts them (§Confidence thresholds). Final's bars are stricter than
   deep's: it argues about what is BETTER, not about where the BUG is, and a
   low-confidence opinion has no right to a table row.

4. **Self-check** (mandatory) — below, on every Critical/High still standing, F7's
   included. It runs before the skeptics, so that none is paid for a finding it drops.

5. **Adversarial verify pass** on every Critical/High that passed the self-check —
   the canonical protocol in `review2/references/verify.md`, with the deep/final
   settings listed under «Adversarial verify pass» above. DEBATE entries and F7
   findings are exempt, for the two different reasons stated there.

### Final mode self-check (step 4)

One pass over those findings, answering for each:

> Is this finding grounded in something **already present** in the diff
> (duplicated code, growing switch, already-conflicting types, already-leaked
> import), or only in a hypothetical future?

If hypothetical-future — fate `hypothetical_future`, and no skeptic. `render` reports
how many were dropped in the Sanity Check. A Critical/High that a skeptic reports in
its own `findings` did not exist at step 4: put the same question to it before it gets
a fate.

## Output

Mode-specific sections are rendered, not written: the section each role's
Medium/Low findings land in is the `section` of that role in
`review2/scripts/roles.json`, and final's «Архитектурный контракт» and DEBATE come
from `contract_line` and `debate`. The summary table keeps its Agent and
Confidence columns in both modes.

Write `decisions.json` per `review2/references/report.md` — a record for every role
of the mode (the extractor, checker and skeptic included when they ran; the floor
rule's skips with their reason), a fate for every candidate that clears its confidence bar, the floor line when
Step 2 fired — then run `render` and relay its output exactly as that file's
§Render and the receipt says. The full report goes ONLY to the report file.
