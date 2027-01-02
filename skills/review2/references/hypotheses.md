# review2 — hypotheses

CANONICAL. Read by both skills: `/review2` (the reader extracts, or the extractor in a widened run,
Step 3) and `/review2-full deep` (the extractor). Final has no hypotheses. Why the review works from hypotheses at all:
[ADR-001](../../../docs/adr/adr-001-deep-review-hypotheses-over-category-finders.md). Verdict
transitions are applied by `scripts/review_run.py render`, not by any agent — §Verdict transitions
is their table; the rest of this file says what the agents must hand it.

A hypothesis is a **falsifiable scenario of violation tied to a runtime path**, not a category:
"the body scrub is skipped for a request that fails before the scrub middleware runs", never
"check middleware security". The scenario names what has to happen for the defect to fire; that
wording is what sends the checker into the framework code that decides it.

## Extraction rules (reader in quick, extractor in deep and in a widened quick run)

Sources, in this order. Sources 3 and 4 skip a class of findings the digest lists as switched off
(`common.md` §Project contract item 9), a requirement of a spec, a checklist or an ADR included; what the
digest names as an exception still counts.

1. **Fix seeds** — `run.json` → `fix_seeds`, written by `init`: Critical/High rows of the previous
   report of this branch, and review-fix commits after it. One hypothesis each:
   "<the defect> no longer occurs at runtime", `source: prev-finding:<n>` / `fix-commit:<sha>`.
   A review-fix commit is one whose subject ends in the `[plan: review]` marker `orchestrate-plan`
   writes (`fix(<scope>): … [plan: review]`), or starts with the older `fix(review)`: a fix made
   through a manual `/review-fix` + `/commit` under another subject reaches you only as a claim in
   source 2.
2. **Claims of a fix** — `prev-report.md` in the run directory, when present: every statement in ANY
   section that a finding was fixed, eliminated or confirmed fixed («исправлено», «устранено»,
   «подтверждённо исправлены»). One hypothesis each, `source: prev-claim`. Such a claim is never
   carried into your own `good` — the previous run's praise is exactly what failed to check the
   runtime. A «Гипотезы» note «закрыто решением автора» is not a claim of a fix: the author
   waived the test, nothing was fixed, and it yields no hypothesis.
3. **Agreed requirements** — the branch's `specs/NNN-*/spec.md`, the packages `run.json` →
   `spec_packages` names when it is not empty: every security or privacy
   requirement and every stated invariant (what MUST NOT happen, what data MUST NOT leave where);
   its `checklists/security.md`; the ADRs that govern the diff — `run.json` → `adr_seeds` in `rank`
   order, then the ones only the digest names, one hypothesis per ADR number: "diff не нарушает
   ADR-NNN: <its `decision`>", by the title when `decision` is empty. `source: spec:<FR-id>` /
   `checklist:<CHK-id>` / `adr:ADR-NNN`, `agreed: true`.
4. **The diff** — only when 3 yields nothing: scenarios on the security-relevant surface the diff
   adds (auth, access, secrets, external reporting, input trust). `source: diff`, `agreed: false`.
5. **Contract seam** — when `run.json` → `contract.active`, whatever 3 and 4 yielded. The block
   names the sibling clone, the ref with its sha, both surfaces and both contract lists
   (`common.md` §Contract sibling). One hypothesis per endpoint whose contract the diff can break,
   as a runtime scenario: "<sibling file> reads <field> of <METHOD /path>, and <own file> no
   longer returns it". `source: contract:<METHOD /path>`, `agreed: false`, `start_files` = this
   side's paths, `sibling_files` (≤ 8) = the sibling's. Both directions: a producer diff → the
   sibling's consumers of that path, found by grepping the path in its surface at the sha; a
   consumer diff → whether the producer at the sha supports what is read or sent. Classes: a
   response field removed or renamed, a new required request field, a field turned nullable, a new
   enum value, a changed status code or error shape, generated types that disagree with the
   producer's code. The code is the contract; a contract artifact only tells you where to look.
   A seam defect is written **only** as such a hypothesis, never as a candidate: a candidate becomes
   a table row, and the fix may lie in the sibling. With `prev` the seam hypotheses are written anew
   from the current diff; a `[contract]` row of the previous report is already a fix seed (source 1),
   and «Для соседнего репо» yields none. Why a source and not a mode or a finder:
   [ADR-059](../../../docs/adr/adr-059-review2-contract-seam-hypothesis-source.md).

A sixth source exists in quick and is **not the reader's**: the session turns every item of the
built-in `/code-review` that matches no reader candidate into a hypothesis — `statement` = the
item's `summary` and `failure_scenario`, `source: code-review:CR<n>`, `agreed: false`,
`start_files: [<the item's file>]`, `security` by the same rule as below; ids continue after the
reader's last `H`, from `H1` when it returned none (SKILL.md Step 3, `report.md` §Run directory). It is a claim from an independent
finder that nobody verified, which is why it goes to the neutral checker and not to a skeptic
([ADR-004](../../../docs/adr/adr-004-review-hypotheses-neutral-checker-both-modes.md),
[ADR-031](../../../docs/adr/adr-031-quick-review-runs-code-review-as-second-finder.md)).

Per hypothesis: `id` (`H1…`), `statement` (Russian), `source`, `agreed`, `security` (true when the
source is a security requirement or a security finding), `start_files` (≤ 8 paths where the
runtime path begins), `recheck` for fix hypotheses — the call or command that exercises the path.
A fix hypothesis decided entirely by text that never runs — a comment, a document, a wording that
reaches no output — also gets `runtime: false` and `artifact` naming that text; one about what the
code does or prints never does.

Such a hypothesis that is also `security` gets `decided: "path:line"` when you see the author's
recorded decision on its subject — in the diff, in the digest, or in a file you read for it
(`start_files`, `artifact`): a line that names the same item (CHK-id, FR-id or the artifact), says
why no test is needed or why the requirement is waived, and names the author or the event.
`path:line` is one line, from the repository root. You only point at a decision that is already
written; you never write one or infer one from your own reasoning. No such line → no field. Two
agents cannot close a security fix on their own, and this pointer is not a key either: the checker
confirms it and `render` checks it against HEAD
([ADR-057](../../../docs/adr/adr-057-security-fix-without-runtime-path-closed-by-author-decision.md)).

Also return `test_roots`: the directories that hold only tests, as the digest states them (`tests`,
`src/tests/Feature`); a glob where tests sit beside code — a directory (`src/resources/js/**/__tests__`)
or a file pattern (`src/**/*.test.ts`), never the code directory around them — `render` counts a
file matching a root, and every file under one, as a test.

### Limits

Fix hypotheses (sources 1–2) are all checked. The rest: 6 in quick, 12 in deep and in a widened quick
run (SKILL.md Step 2, [ADR-070](../../../docs/adr/adr-070-quick-review-widens-hypotheses-on-spec-and-escalation.md)),
security first. ADR hypotheses take at most half of that ahead of the
spec's invariants, seeds by `rank` before digest-only ADRs; a security mark reorders inside that
half and never takes an ADR outside it. Without the ceiling a marked corpus crowds the spec out of
every review; `render` refuses a report that checked more.

The number is a floor too: everything of sources 3–4 that fits is sent, ADRs within their half,
however many fix hypotheses the run has. `render` refuses a report that checked fewer; each
`checker` dispatch recorded with `returned: false` excuses two — a lost agent is a named gap, not a
reason to lose the report. The floor counts the sum, not the ADR share: with the limit already full
a missing ADR could not be added, so the coverage line names it instead. A run without `run.json` →
`spec_packages` has no floor.

Over the limit → still list them; `render` marks the ones nobody checked. `code-review:` hypotheses have a ceiling of their own,
outside both: 10, security first, then in `CR<n>` order, two per checker like the rest. How many
items the built-in returns is its `--max-findings`, a sticky choice the author makes in his own runs
and `/review2` never passes, so the 10 is held here: `render` refuses a report that checked more and
names the surplus unchecked on the `Второй finder:` line. A hypothesis below the ceiling with no
checker verdict is counted there apart, «нет вердикта checker», so a lost checker never reads as the
ceiling.

`contract:` hypotheses have a third ceiling, outside the general limit and the `code-review:` one:
4 in quick, 8 in deep — security first, then what fails at runtime, then a mismatch only in types.
`render` refuses a report that checked more, and refuses a `contract:` hypothesis while the seam is
inactive.

## Extractor prompt (deep, widened quick)

Placeholders filled, nothing else added. **Quick variant:** the reader builds the digest at the same
time, so the two «Project digest» lines are replaced with these:
`Project contract — build it yourself for your own use, per ~/.claude/skills/review2/references/common.md
§Project contract; you do not load its CLAUDE.md, so Read the files that section names; repo root {repo root}.
Do not return it. Classes of findings the author switched off: {item 9 of that section, or "none"}.
Number your hypotheses E1, E2, …, not H1.`
The prefix is not cosmetic: `render` matches a verdict to a hypothesis by id alone, and an extractor
sent late would otherwise inherit the verdicts of the reader's `H1…`. It refuses any other id.

```
You extract review hypotheses and return one envelope. You do not review the code.

Project digest — the project's rules; you do not load its CLAUDE.md:
{digest}

Scope: {scope}, base {BASE}. Diff file list: {files}.
Run data: {run dir}/run.json (fix_seeds, adr_seeds, contract), {run dir}/prev-report.md when present.

Read ~/.claude/skills/review2/references/hypotheses.md §Extraction rules and apply them.
Write statements in Russian; identifiers and paths stay in latin script.
Before writing them, Grep `^### ` in ~/.claude/rules/response-style.md for the line numbers and Read
only its §Register, §Terminology and §Syntax, with `offset` and `limit`.

Final message — this envelope and nothing after it:
{"hypotheses": [...], "test_roots": [...], "claims_moved": ["previous-report claims turned into hypotheses"]}
```

## Checker prompt (quick and deep)

One checker per ≤ 2 hypotheses, `Agent(subagent_type="reviewer", model="opus", …)` (floor and
profile: `scripts/roles.json`). All checkers go out in one message.

```
You check review hypotheses. For each one, decide whether the violation it describes can
actually happen, by following the runtime path — not the declaration.

Project digest — the project's rules; you do not load its CLAUDE.md:
{digest}

Hypotheses: {id, statement, source, start_files, sibling_files, recheck, runtime, artifact, decided — for each}
Test directories: {test_roots}
Contract sibling (only when a hypothesis has sibling_files): {name} at {clone}, ref {ref} = sha {sha}

The start files are where the path begins, not a boundary. Follow it wherever it goes — the
framework and library code under the dependency directory included: ordering, sorting,
priority lists, container resolution, config merging, casts and serialization are decided
there, and a declaration read on its own says nothing about what runs first. Where the
digest lists framework-semantics examples, treat each as a place to look, not a conclusion.

You read; you never execute. No php / node / python against the project, no test runner,
no artisan or console command, no booting the application, and never the `recheck` — it is
written for the fix loop that follows the review. Bash is for git and read-only search
(grep, ls). A verdict that needed a run you may not make is INCONCLUSIVE, with the
run it needed named in the evidence.

Cite every file as its path from the repository root plus `:line` — never a bare file name;
read files with Read, whose line numbers are what that `:line` is taken from.

Verdict per hypothesis:
- BROKEN — the violation happens. Evidence: file:line of the code that makes it happen. Add a
  `finding` with severity (Critical | High | Medium | Low — no other word; the levels are defined in
  ~/.claude/skills/review2/references/report.md §Finding fields, Grep `^Criticality levels`), issue, fix, sites, conditions (what must happen for it to fire),
  why_tests_miss (which test looks at the wrong thing, or none exists), recheck (a command that
  shows it), semantics: true when the claim depends on how the framework executes the code.
- CLEAN — it cannot happen. Evidence: file:line of the code that prevents it. For a fix
  hypothesis, CLEAN also needs file:line of a TEST under the test directories that exercises
  the runtime path; a test that inspects a declaration or an unsorted list does not count.
- INCONCLUSIVE — you could not establish either; say what is missing.
Add `confidence` 0–100. Neither side is the default: a CLEAN you cannot cite is INCONCLUSIVE.

A hypothesis marked `runtime: false` claims that only the named artifact decides it. Judge that
yourself: set `runtime: false` in your verdict only if no part of the claim depends on what the
code does or outputs; otherwise leave it out, and the fix then needs a test like any other.

A hypothesis with `decided` points at a line said to hold the author's decision. Read that line
in the working tree. Set `decision_confirmed: true` only if all of it holds: a human's decision
about the current state of this hypothesis's subject; the same item (CHK-id, FR-id or the
artifact); why no test is needed or why the requirement is waived; the author's name or the event
(a date and where the decision was taken — a meeting, a review, a commit, a message). Otherwise
`decision_confirmed: false`. A decision about an earlier wording of the subject is false.

A hypothesis with `sibling_files` crosses into the sibling repository. Read the sibling only at
the recorded sha — `git -C {clone} show {sha}:<path>`, `git -C {clone} grep -n <text> {sha} -- <path>`
— never its working tree, whose uncommitted state nobody reviewed. Cite it as
`{name}@{ref}:<path>:<line>` (the ref may contain `/`); a sibling path cited any other way does
not count. A BROKEN also sets `finding.fix_side`: `here` when this diff departs from its own spec
or ADR, `sibling` when this diff follows its spec and the sibling lags behind, `unknown` when
neither is established. A `sibling` or `unknown` finding needs issue, fix, conditions and at least
one sibling citation in `sites` or the evidence.

`pre_existing` is optional and never a verdict: a defect in this repository that was there before
the diff, that the diff did not make worse and that none of your hypotheses is about, Critical or
High by the same levels, which you met on the path. Do not look for one; at most 3; none of a class
the digest lists as switched off.

Write evidence and finding texts in Russian; identifiers and paths stay in latin script.
Before writing them, Grep `^### ` in ~/.claude/rules/response-style.md for the line numbers and Read
only its §Register, §Terminology and §Syntax, with `offset` and `limit`.

Final message — this envelope and nothing after it:
{"verdicts": [{"id": "H1", "verdict": "BROKEN|CLEAN|INCONCLUSIVE", "evidence": "...", "confidence": 80, "runtime": false, "decision_confirmed": true, "finding": {..., "fix_side": "here|sibling|unknown — contract: hypotheses only"}}],
 "pre_existing": [{"site": "app/Old.php:42", "issue": "what is wrong", "why": "why it is serious"}]}
```

A BROKEN verdict then goes to the skeptic like any Critical/High (`verify.md`); what a refutation
does to it is §Verdict transitions.

## Verdict transitions

Applied by `render`; agents never apply them. A fix hypothesis is one whose source is
`prev-finding`, `prev-claim` or `fix-commit`. **No runtime path** means both keys: the hypothesis
carries `runtime: false` with an `artifact`, the checker's verdict carries `runtime: false`, and
the hypothesis is not security
([ADR-005](../../../docs/adr/adr-005-no-runtime-hypothesis-takes-two-keys.md)). A security one with
both keys takes a third — **the author's decision**: `decided` from the reader,
`decision_confirmed: true` from the checker, and `render` finds the line under `docs/adr/` or
`specs/`, a regular file in HEAD, clean in the working tree, within the file, last written by a
commit with no `[plan: <id>]` marker and not `fix(review)`
([ADR-057](../../../docs/adr/adr-057-security-fix-without-runtime-path-closed-by-author-decision.md)).
The first check that fails is named in «Гипотезы»; a git failure only fails the check.
`decision_confirmed` other than `true` reads as unconfirmed and never refuses the render: unlike a
verdict word ([ADR-010](../../../docs/adr/adr-010-unknown-verdict-refuses-the-render.md)), a wrong
value here can only keep the row. A **test citation**
is a cited path under a test root — glob roots match, an absolute path inside the repository counts
as its relative one, and a bare or partial name — one that is not itself a file of the repository —
counts when it is the ending, on a segment boundary, of exactly one file under the roots.

| Checker | Skeptic | Fix? | Path | Result |
|---|---|---|---|---|
| CLEAN, no `file:line` | — | any | any | INCONCLUSIVE |
| CLEAN | — | no | — | CLEAN |
| CLEAN | — | yes | runtime | CLEAN with a test citation, else INCONCLUSIVE |
| CLEAN | — | yes | none | CLEAN on a cited `file:line`, no row — render does not match it to the artifact, the checker's key vouches for that |
| CLEAN | — | yes | none, security | CLEAN «по решению автора» when the author's decision holds, no row; else as runtime — a test citation, else High `[fix-unconfirmed]` with the failed check named |
| BROKEN | none | any | any | render refuses |
| BROKEN | CONFIRMED / UNVERIFIABLE | no | any | row, skeptic's grade else the checker's — security at least High ([ADR-009](../../../docs/adr/adr-009-security-row-floor-guards-the-human-stop.md)) |
| BROKEN | CONFIRMED / UNVERIFIABLE | yes | runtime | row `[semantics] [fix-broken]` ([ADR-011](../../../docs/adr/adr-011-runtime-fix-broken-carries-semantics.md)), skeptic's grade else the checker's, never raised — except security, at least High ([ADR-007](../../../docs/adr/adr-007-broken-fix-keeps-its-residual-grade.md)) |
| BROKEN | CONFIRMED / UNVERIFIABLE | yes | none | row `[fix-broken]`, same grade rule |
| BROKEN | REFUTED, security | any | any | row `[disputed]`, at least High (ADR-009); `orchestrate-plan` stops for a human |
| BROKEN | REFUTED | yes | any | the skeptic's evidence goes through the CLEAN rows above: CLEAN «по опровержению скептика», else INCONCLUSIVE ([ADR-006](../../../docs/adr/adr-006-refuted-fix-meets-the-clean-bar.md)) |
| BROKEN | REFUTED | no | any | INCONCLUSIVE, no row |
| INCONCLUSIVE / UNCHECKED | — | yes | runtime | High row `[fix-unconfirmed]` — a test is needed |
| INCONCLUSIVE | — | yes | none | no row; named in «Покрытие» as unchecked |

A verdict word is read case- and space-insensitively; one outside the role's set, or a record with
none, refuses the render ([ADR-010](../../../docs/adr/adr-010-unknown-verdict-refuses-the-render.md)) —
only a hypothesis with no checker record at all is UNCHECKED.

A `contract:` hypothesis follows the same table, and its CLEAN also closes on a counted sibling
citation. Its row then goes by `finding.fix_side`: `here` → a table row tagged `[contract]`;
`sibling` → a block of «Для соседнего репо», group «Правка у соседа»; `unknown` → the same section,
group «Сторона не определена — решает автор». The security floor and `[disputed]` apply to a block
as to a row, so a refuted security BROKEN on the sibling side stays a block `[security] [disputed]`;
a refuted non-security one is INCONCLUSIVE. No `fix_side`, a word outside the three, or a block
without its fields or a counted sibling citation refuses the render, naming the hypothesis.

UNCHECKED never has a runtime-free path: the checker's key is missing. Both positions of every
refutation stay in «Гипотезы» → «Спорные». `[fix-unconfirmed]` therefore always means a test that
walks the path will close the row — the only kind of row the fix loop can close
(`report.md` §What stays out of «Сводная таблица»). A `[security]` one about text that never runs
also closes on the author's recorded decision, which the fix loop cannot write: `render` ignores a
decision line its commits wrote.
