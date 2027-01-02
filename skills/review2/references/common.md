# review2 — shared process contract

CANONICAL. Read by both skills — `/review2` (quick) and `/review2-full`
(deep / final). Neither `SKILL.md` keeps a second copy: an edit here changes both
modes at once.

**Language split, binding on every file of this skill pair:** instructions are
English, the emitted report is Russian. The Russian strings quoted below and in
`report.md` are output literals and a parsed contract — translate one and
`orchestrate-plan` stops recognising the report. This paragraph is the rule's
one home; an agent prompt that must carry it (chainless agents read none of
these files) restates it in one line.

The report is human-read, so its Russian prose follows
`~/.claude/rules/response-style.md` §Register, §Terminology and §Syntax.
`reviewer` runs with `omitClaudeMd: true` and never sees that file on its own:
every prompt line that restates the language rule also tells the agent to Grep
the headings and Read those three sections, not the whole file, before writing.

When each shared file is read is set by the dispatching skill's Step 1.

## Scope

Determine the review scope from arguments or default to uncommitted diff.

First, detect the base branch: the first existing ref in the order `default_base` in
`~/.claude/skills/speckit-retire/scripts/common.sh` holds — its comment is the why. The order is
copied, not sourced: this snippet, `/pr-describe`, `/roadmap`, `/speckit-gates`, `/orchestrate-plan`
and the `/speckit-retire` SKILL.md each carry it in a script or in prose. Change it in every copy;
`scripts/check-contract.sh` compares each one with `default_base` and fails on the one left behind:
```
BASE=
for r in origin/staging staging "$(git symbolic-ref -q --short refs/remotes/origin/HEAD)" \
         origin/main main origin/master master; do
  [[ -n "$r" ]] && git rev-parse --verify --quiet "$r^{commit}" >/dev/null && { BASE=$r; break; }
done
```
`BASE` empty → the `branch` scope and the auto-fallback print one line, `base: не найдена — нет ни
staging, ни origin/HEAD, ни main, ни master`, and stop; the other scopes do not need it.

**A base the author names wins over this order.** `vs <ref>` or `относительно <ref>` in the
arguments sets `BASE=<ref>` (consuming both tokens, so neither reaches the free-text hint), resolved
like `since`'s ref — `since: ссылка <ref> не найдена`'s twin is `base: ссылка <ref> не найдена`, and
the run stops. It implies the `branch` scope unless another scope token is present. When the named
base and the detected one give the same diff, `init --base` still gets the named one and one line says
they coincide: a report headed with the detected base after `vs main` reads as the wrong review even
when its diff is right.

| Argument | Scope | Git command |
|----------|-------|-------------|
| _(empty)_ | Uncommitted + staged + untracked changes; **auto-fallback to branch vs base when the working tree is clean** | `git diff` + `git diff --cached` + `git ls-files --others --exclude-standard`, else `git diff $BASE...HEAD` |
| `branch` | All commits on current branch vs base | `git diff $BASE...HEAD` |
| `staged` | Only staged changes | `git diff --cached` |
| `since <ref>` | Commits on the current branch after `<ref>` — the tail of a long branch that an earlier review did not cover | `git diff <ref>...HEAD` |

`since` consumes the next token as `<ref>` (a sha, tag or branch); neither token
reaches the free-text hint. The ref must resolve:
`git rev-parse --verify --quiet "<ref>^{commit}"`. `since` with no following
token, or a ref that does not resolve → print one line, `since: ссылка <ref> не
найдена`, and stop. No fallback to `branch`: a review of a range other than the
one asked for reads exactly like the asked one.

`prev <path>` is not a scope: it names the previous report of this review, whose
fixes the run re-checks as hypotheses (`hypotheses.md`). It consumes the next
token exactly as `since` does and combines with any scope. The path must be an
existing file; otherwise print one line, `prev: отчёт <path> не найден`, and stop —
a run that silently lost its previous report would accept every fix it claimed.
Without the token, `init` takes the newest report of the same slug in the report
directory (`report.md` §Where the report goes). `orchestrate-plan` passes it
explicitly on every review after its first.

`deep` and `final` are **modifiers** owned by `/review2-full`, not scopes: the
base scope (uncommitted / branch / staged / since) is resolved by this table
first, then that skill's agent pipeline runs on the resolved diff.

**Token rule — canonical here, both `SKILL.md` Step 0s point to it.** Mode
keywords are matched as **whole whitespace-delimited tokens**, never as
substrings. `finalize the parser` and `deeply nested` are free-text hints, not
mode requests; free text that is not a recognised keyword feeds the «Что
реализовано» section and nothing else. The token `quick` is recognised and
consumed as a no-op (quick is already `/review2`'s own mode) — it must not leak
into the free-text hint.

### Context

Resolve the scope and gather the diff FIRST, then run the pre-flight («Project contract» below) — in quick, hand it to the reading agent instead of running it here. The pre-flight informs the *review* of the diff, not its *collection* — running it before the empty-diff gate is the expensive way to learn there is nothing to review. Its rules are not advisory: a review comment that contradicts the repo's own rule file is a bug in the review.

Gather **only** the diff matching the resolved scope — do not run unnecessary commands. In quick the main session runs them with `--name-only` for the gate and the counts, and the patch is read by the reading agent (`review2/SKILL.md` Step 3).

- If scope is _(empty)_: run `git diff`, `git diff --cached` and `git ls-files --others --exclude-standard`.
  **Untracked files are part of this scope.** `git diff` cannot see them, and a new file is the change most worth reviewing; Read each untracked source file and review it as a whole-new-file addition. A partially staged file appears in both diffs — treat the two hunks as one change, never as two findings.
  **Auto-fallback:** if both diffs are empty AND there are no untracked source files (truly clean working tree), do NOT stop — switch to branch scope and run `git diff $BASE...HEAD` and `git log --oneline $BASE...HEAD`. Announce the switch in one line, verbatim: `Рабочее дерево чистое — review ветки vs $BASE.` From this point treat the run exactly as `branch` (keeping the `deep` / `final` modifier if one was present).
- If scope is `staged`: run only `git diff --cached`
- If scope is `branch`: run `git diff $BASE...HEAD` and `git log --oneline $BASE...HEAD`. The coverage line names the commit count; above 30, or with `git rev-list --first-parent --merges $BASE..HEAD` non-empty, one line before the review starts says so and names the narrower range — `since <sha>` after the latest such merge, or after the first commit of the work being reviewed when the author named it. The run does not stop: as with `since`, the range is the author's call. A long-lived branch carries other packages' commits, and a review of all of them buries the work at hand.
- If scope is `since <ref>`: run `git diff <ref>...HEAD` and `git log --oneline <ref>..HEAD`. Two checks come first; each that fires is announced in one line before the review starts and repeated in the coverage line:
  - `git merge-base --is-ancestor <ref> HEAD` fails → the three-dot diff starts at the merge-base, not at `<ref>`. Name the merge-base sha.
  - `git rev-list --first-parent --merges <ref>..HEAD` is non-empty → each such merge brings in commits that are not this branch's own work (usually the base merged into the branch), and their changes enter the diff. Name the latest such merge: `since <that sha>` is the range of the branch's own work after it.
  Neither check stops the run. The range is the author's call, and the line is what lets them make it.
- For `staged`, `branch` and `since`, untracked files are outside the scope by definition — but when `git ls-files --others --exclude-standard` shows any, say so in the coverage line of the Sanity Check instead of leaving them silently unmentioned.

**Empty-diff gate.** If the diff is empty after applying the rules above (including the auto-fallback), print «Нет изменений для review» and stop — no further reads, no agents, no report file. For an explicit `branch`/`staged`/`since` scope there is no fallback: an empty diff stops immediately.

### Start the run

Right after the gate passes, before any agent is dispatched, from the reviewed repo's root:

```
<the scope's path list, below> |
python3 ~/.claude/skills/review2/scripts/review_run.py init --mode <quick|deep|final> \
  --scope <uncommitted|staged|branch|since> --base "$BASE" [--ref <ref>] [--prev <path>] \
  --report <report path per report.md §Where the report goes> --paths-from - \
  [--code-review-contract] [--hypothesis-contract]
```

Both flags are passed only when the skill's own SKILL.md says so, never because this file lists them:
this file is read fresh while a long session may still hold an older SKILL.md, and a flag vouches for
that text. `--hypothesis-contract` — quick and deep — turns on the widened ceiling and the floor of
`hypotheses.md` §Limits.

`/review2` (quick) always passes `--code-review-contract`; `/review2-full` never does. It tells
`render` that this run's skill text knows the `code-review` role, so the role's guards apply
(`report.md` §`decisions.json`) — a session still holding the older text gets no refusal it cannot
satisfy.

| Scope | Path list |
|---|---|
| `uncommitted` | `{ git -c core.quotePath=false diff --name-only --no-renames HEAD; git -c core.quotePath=false ls-files --others --exclude-standard; }` |
| `staged` | `git -c core.quotePath=false diff --cached --name-only --no-renames` |
| `branch` | `git -c core.quotePath=false diff --name-only --no-renames "$BASE...HEAD"` |
| `since` | `git -c core.quotePath=false diff --name-only --no-renames "<ref>...HEAD"` |

The scope passed is the resolved one — `branch` after an auto-fallback. `--no-renames` makes a
rename arrive as both of its paths and a deletion as its old one; `diff HEAD` covers the staged and
the unstaged half of `uncommitted` in one list; `core.quotePath=false` keeps a non-ASCII name a
path instead of a C-quoted string no glob matches. `init`
records HEAD, which `render` compares before writing (a moved HEAD refuses the report), reads the
previous report before anything can overwrite it, and writes `.review2-run/run.json` with the fix
seeds and the ADR seeds — ADRs whose `Affects` globs cover those paths
(`~/.claude/skills/docs-for-agents/SKILL.md` §ADR contract). Its stdout is that file with the ADR
seeds cut to id and rank. Three fields of it are read here, the rest by the agents from the file:

- `source_files` — changed source files of the path list, every mode; the script holds the one
  definition of a source file (ADR-034). It is the count §Scale and the deep gates take.
- `escalation_auto` — quick only: the escalation reasons a path decides, in receipt form
  (`больше 20 исходных файлов (37)`, `миграция: <path> (+2)`). `/review2` Step 2 takes them as
  given.
- `spec_packages` — with `--hypothesis-contract`, quick and deep: the branch's packages under `specs/`
  whose `spec.md` exists. The ones a `Spec: NNN` trailer names in the range's own commits that touch
  more than `specs/` and `docs/`, a number two packages share naming neither; no such trailer, or only
  retired packages → the ones the path list touches. What a merged base brought into a `since` range
  counts in neither. Non-empty is one of the three conditions that widen a quick run (`/review2` Step 2).

All three are `null` only without `--paths-from`. Non-zero exit → print its stderr and stop.

`init` also reads the repo's `**Contract sibling:**` line on its own — no flag — and writes
`run.json` → `contract` (§Contract sibling).

### Scale the run to the diff

The count is `source_files` from `init`'s summary (§Start the run) — never a count of
your own: the script classifies the same path list the scope's commands print,
untracked files included where the scope has them. The tier and the count are
reported once, in the coverage line of the Sanity Check; don't also announce them
mid-review.

| Changed source files | How to run |
|---|---|
| ≤ 5 | One pass; every category applied to each file as it is read. |
| 6–20 | As written: quick = one pass over the whole diff; deep / final = full agent fan-out. |
| > 20 | Batch by module: run the categories over one module, record its findings, move on. Cross-cutting checks (repeated hacks, inconsistent renames, the sibling grep from «What counts as a finding») run once at the end over the findings list, not over a re-read of every file. In deep / final, agents of the same specialization split the diff by module instead of each getting everything: `review_run.py shard --role <role> --files-from <list>` cuts the groups from `scripts/roles.json` — at most 20 files a group, at most 5 groups, past 100 files the groups grow instead of multiplying. |

Never drop a **category** to save context — drop **repetition** (re-reads), never
coverage. Anything genuinely left uncovered goes into the coverage line of the
Sanity Check, not into silence.

Both ends of that range are mode-specific and live with the mode that owns them:
`/review2` escalates upward (a diff too big or too load-bearing for a single
pass), `/review2-full` reduces downward (a diff too small to earn a 12-agent
fan-out). Neither rule is restated here.

### Contract sibling

CANONICAL for the FE↔BE seam: the declaration, pairing and ref choice. `scripts/contract_seam.py`
implements it; `hypotheses.md` says what the agents do with the result. Why pairing goes by origin
and the ticket key with a fallback:
[ADR-060](../../../docs/adr/adr-060-review2-contract-sibling-pairing.md); why the key is any
upper-case prefix, taken whole: [ADR-063](../../../docs/adr/adr-063-review2-ticket-key-any-prefix-paired-whole.md).

A repo whose API has a consumer or a producer in another repository declares it with one line in
its root `CLAUDE.md`; each side describes only itself:

```
- **Contract sibling:** <sibling origin> · surface: <glob>[, <glob>…][ · contract: <artifact>[, <artifact>…]]
```

- `surface` — this side's paths the API passes through: routes and the HTTP layer of a producer,
  the client and its types of a consumer. Glob: `**` is zero or more directories, `*` stays inside
  one segment, the rest is literal (`[tenant]` is a directory name); the whole path must match.
- `contract` — this side's contract artifacts (generated types, documents, `scramble`). A comma
  inside parentheses belongs to its item. They are navigation: the code is what the contract is,
  and a document that disagrees with it is drift (7c) in the review of its own side.
- An unknown field, an empty origin, no `surface` or two such lines → a parse error.

`init` pairs the two sides, in this order; the first step that fails ends the pairing with
`checked: false` and its reason, and never fails `init`:

1. **Clone.** The sibling origin and this repo's `origin` are normalized to `host/path`, lowercase,
   without scheme, user, port, the leading `/` and `.git` — `git@github.com:/x/y.git` and
   `https://github.com/x/y` are one repository. Candidates are the git checkouts 1–2 levels under
   the parent of this repo's root whose `origin` matches; worktrees of one clone (one
   `--git-common-dir`) are one clone, named by its main checkout. A relative path in the
   declaration was rejected: from a worktree `../work-backend` leads to a checkout on `staging`.
2. **Ref.** The sibling's branches are local and `origin/*`, a local branch and its `origin/` copy
   counted once, the local one taken. The first rule that yields a branch picks it
   ([ADR-066](../../../docs/adr/adr-066-review2-sibling-ref-same-name-then-diff-base.md)):
   1. **Same name** — the sibling has a branch named exactly as this repo's (detached HEAD has none).
   2. **Ticket key** — the keys are the `<PREFIX>-<n>` in this repo's branch name, case-sensitive:
      upper-case Latin letters and digits starting with a letter, a hyphen, a number — `TASK-2187`,
      not `the-2`. The key is the first of them the sibling has a branch for, so `UTF-8` ahead of
      `TASK-12` in `fix/UTF-8-TASK-12` does not hide the real key; none has a branch → the first one
      names the reason. The sibling's branches carrying the same key whole — not the same number
      under another prefix: exactly one → that branch.
   3. **This diff's base** — `init`'s `--base` without `origin/`, when the sibling has a branch of
      that name.
   4. **Integration branch** — `default_base` of `~/.claude/skills/speckit-retire/scripts/common.sh`
      run in the clone, its local copy when there is one.

   Rules 3 and 4 carry the reason rule 2 failed. Several clones → the one where rule 1 or 2 found a
   branch, else the first by path. `init` never fetches: what is not in the clone's refs is not
   checked.
3. **Mutual reference.** The sibling's `CLAUDE.md` is read at the chosen sha (`git show`); its own
   line must parse and name this repo's origin.
4. **Active.** The seam is active when a scope path matches this side's `surface`; inactive, no
   hypothesis of the seam is written and the receipt prints nothing of it.
5. **Uncommitted sibling work.** Sibling files under its surface that are dirty in the worktree
   where the chosen branch is checked out go to `dirty_paths`; the receipt counts them.

Everything about the sibling is read at the recorded sha only — `git -C <clone> show <sha>:<path>`
— and cited as `<name>@<ref>:<path>:<line>`, `name` being the last segment of its origin. A
citation counts when the path exists at that sha and the line is within the file. No block at all
in `final` mode or when this repo declares nothing: such a run's report and receipt are those of
a repo without the seam.

The block `run.json` → `contract` — `init` writes it, `render` only reads it:

| Field | Type | When |
|---|---|---|
| `checked` | bool | always; `false` — the seam is not checked |
| `reason` | string | with `checked: false` |
| `active` | bool | with `checked: true`; `false` — the scope missed `surface` |
| `sibling` | `{name, origin, clone, common_dir}` | with `checked: true` |
| `ref` | `{name, sha, date, rule}` | `rule` is `branch`, `ticket`, `base` or `integration`, the last two with the reason the ticket key failed (no branch, several branches, no key) |
| `own_surface`, `sibling_surface` | list of globs | with `checked: true` |
| `own_contract`, `sibling_contract` | list | when the line has the field |
| `dirty_paths` | sibling paths | empty when clean |
| `touched` | scope paths that matched `own_surface` | with `active: true` |

## Project contract (pre-flight — all modes)

Runs in every mode, after the empty-diff gate has passed and before the diff is
reviewed. Output is a **digest of ≤40 lines**, injected verbatim into every
agent prompt — quick's reading agent, the extractor, the finders, the hypothesis
checkers, the skeptics. Agents receive the digest, never the raw source files — a
12-way fan-out of a 40 KB checklist is the most expensive mistake available in
this skill.

**Who builds it, and why that differs by mode.** In deep / final the dispatching
session builds it: 12–14 agents receive the same digest, and reading the sources
once instead of per agent is the whole saving. In **quick there is exactly one
recipient**, so the digest is built by the reading agent itself, as the first
thing it does, and the dispatching session runs no pre-flight at all — it only
names the sources in the prompt and passes item 9, which the reader has no way to
see (cost: `~/.claude/docs/subagent-routing.md` §Measurements). The reading agent returns the digest in its envelope, because the
checkers and skeptics dispatched later need the same rules and nothing else in the
session holds them. A widened quick run has a second early recipient, the extractor: it
builds its own and returns none, because waiting for the reader's would make two parallel passes
sequential.

Discover; do not assume. Nothing below names a framework:

1. **Rules & conventions** — `CLAUDE.md` / `AGENTS.md` at the repo root and the
   docs they link. Everything here overrides this skill. **A session building the
   digest already has the root rule files in context — build from those, do not
   Read them again**; the reading agent of quick has no chain, so it Reads them
   once itself. Read only a linked doc that is both absent from context and
   plausibly binding on this diff.
2. **Stack** — the manifest (`package.json` / `composer.json` / `pyproject.toml`
   / `go.mod` / `Gemfile` / `*.csproj`): language, framework, test runner, the
   libraries the diff is allowed to lean on.
3. **Paradigm & layering rule** — from the rule file first, from the top-level
   layout second (`src/{app,pages,widgets,features,entities,shared}` → FSD;
   `domain/ application/ infrastructure/` → DDD; `core/ ports/ adapters/` →
   hexagonal; `controllers/ services/ repositories/` → MVC + service layer).
   None of those → treat what the code already does as the de-facto contract and
   mark every boundary finding **inferred**, so the author can push back. One
   line with its source: `Paradigm: FSD. Cross-slice imports via index.ts.
   Source: CLAUDE.md:42.`
4. **Shared surface already available** — the public barrel of the shared/common
   module, the design-token file, the shared helpers directory, the icon set.
   Names only. This is what turns "a primitive was reinvented here" into "a
   primitive was reinvented here, and `X` already exists" — without it the
   finding is unactionable and gets dropped by the author.
5. **Docs layout** — which of `docs/adr/`, `docs/specs/`, `docs/techdebt/` exist
   and what the rule file calls them. Item 7 names homes from this whenever the
   repo has its own layout, and from the default mapping only otherwise.
6. **Project-local checklist** — if `.claude/review-core/checklist.md` exists, or
   whatever path the rule file names for review dimensions, read it and treat its
   dimensions as **additional** to this skill's categories for the current mode.
   That file is where a repo keeps its stack-specific depth — component budgets,
   token lists, framework traps — which this skill must never hardcode. Where it
   lists how the framework executes code (middleware priority, container
   resolution, casts, event dispatch order), copy those examples into the digest
   as written: they are what marks a finding `semantics` and where a hypothesis
   checker looks first. Absent → skip silently; the universal categories are the
   whole review.
7. **Test roots** — the directories the project's tests live in (`tests/`,
   `spec/`, `__tests__/`…), from the test runner's config or the layout. One line:
   `Test roots: tests/Unit, tests/Feature.` A fix is accepted only with a test
   citation inside them (`hypotheses.md`).
8. **Comment rules** — the bullets of `~/.claude/CLAUDE.md` §Code Comments, copied
   as written: `checklists.md` item 5 tests every comment against them, and the
   agent applying it never sees that file. A session holding the file in context
   copies from there; the reading agent of quick Greps `^## Code Comments` for the
   line and Reads from it with `offset` and `limit` up to the next `## ` heading —
   never the whole file.
9. **Classes of findings switched off** — a standing decision of the author in
   `~/.claude/rules/` that takes a whole class of findings out of review for this
   repo — privacy requirements, where such a decision covers them. One line per
   class, with the decision's own scope and exceptions, worded for the agent that reads it: «not
   reported as a finding, a hypothesis, a knowledge entry or a pre-existing defect; still reported: …».
   No such decision for this repo → no line. An exception is reviewed as usual,
   and a class nobody switched off is never added here on your own judgment.
   Only the dispatching session has those rules in context: in deep and final it
   writes the lines into the digest, in quick it fills them into the reading
   prompt and the reading agent copies them.

Keep the digest to what a finding could actually cite. A pre-flight that grows
past 40 lines is being written for its own sake and is re-sent on every turn.

## What counts as a finding (all modes)

Three admissibility rules, applied before a candidate is written down.

**Grounded in this diff.** A problem that existed at the branch point (for `since`, at `<ref>`) and that
the diff barely touched is not a finding of this review — the author cannot act
on it in this change, and it buries what they can act on. Report what the diff
**created or meaningfully grew**: a new file that lands wrong, a block this
branch added, duplication this branch introduced, a concern wedged into a module
that did not carry it before, an argument threaded through six signatures. A
pre-existing problem qualifies only when the diff made it materially worse, and
then the finding names the added lines that did it. Rank candidates by changed
lines (`git diff --numstat <scope> | sort -rn`), not by file size: a 2000-line
module with a 3-line edit belongs at the bottom of that list.

A pre-existing defect is still not lost when it is serious. Critical or High by
the levels of `report.md` §Finding fields, and met on the way to something else →
one entry in the envelope's `pre_existing`:
`{"site": "path:line", "issue": "what is wrong", "why": "why it is serious"}`, at
most three per agent. Nobody goes looking for one, and a class the digest lists as
switched off stays out. The reader, the finders and the checkers have the field.
`render` prints the entries in «Старые ошибки вне diff», outside the table, the
counts and every fix loop; whether one becomes a `docs/techdebt/` entry is the
author's decision.

**One finding covers every site.** Before writing down a Critical/High
candidate, grep the rest of the scope for the same shape — the sibling function,
the other branch of the same conditional, the twin handler, the second exporter,
the other half of a pair (list/detail, open/close, csv/xlsx) — and record **all**
the sites in that one finding. This is a contract rule, not a thoroughness rule:
the report is the input to `/review-fix` and to `orchestrate-plan`'s fix loop, so
a finding naming one of three sites gets one of three fixed and the other two
ship. Medium/Low are exempt — there the grep costs more than it returns.

**Not the linter's job.** Never hand-grep for what the project's own tooling
already reports: unused imports and variables, import order, trailing commas,
whitespace, formatting, tab/space mixing. This skill does not run lint /
type-check / tests — that is the author's gate and `/review-fix`'s closing step —
and it does not spend a report slot on their output either. Say so in the
coverage line instead of implying the gates were checked.

## Hypotheses, clarification and verify

- `~/.claude/skills/review2/references/hypotheses.md` — where hypotheses come from,
  their limits, the extractor and checker prompts. Read by the agent that extracts
  them (quick's reader, the extractor in deep and in a widened quick run) and by the
  dispatching session before the checkers go out; final has none.
- `~/.claude/skills/review2/references/verify.md` — the clarification phase and the
  adversarial verify pass, kept apart because most runs reach neither; the
  dispatching session reads it, the agents it spawns do not.
