# review2 — clarification and adversarial verify

CANONICAL. Read by both skills — `/review2` (quick) and `/review2-full`
(deep / final). Neither `SKILL.md` nor `common.md` keeps a second copy.

## Clarification phase

Applies to **all** modes: quick / deep / final (including `branch` / `staged` / `since` variants). Timing differs by mode, because the trigger condition below needs candidate findings to exist: in deep / final the finder pass is the agent fan-out, so the phase runs AFTER the pre-flight and the diff are in hand but BEFORE agent dispatch (`review2-full` Step 3) — the orchestrator forms its candidates from the diff itself. In quick the candidates only exist once the reading agent returns, so the phase runs on the questions its envelope carries, after the reading pass (Step 3) and before the adversarial verify pass (Step 5) of `review2/SKILL.md` — asking earlier would require a hidden pre-scan, which is the pass run twice.

### When to ask

ONLY if at least one condition holds:

> At least one candidate finding with criticality ≥ High changes its **existence**, **severity**, or **fix proposal** depending on the answer.

If every candidate High/Critical finding is stable across all possible answers — **skip** the phase silently and move straight to review. Do NOT announce "no questions" — just proceed.

### What NOT to ask

- Anything that unambiguously follows from `CLAUDE.md` / `specs/NNN-*/` / `docs/` — re-read the context.
- Anything that only affects Low/Medium findings — too low to justify interrupting flow.
- "General direction" questions ("should I be strict?", "does performance matter?") — only concrete questions about a specific finding.
- Taste / style (naming style, formatting, comment preferences).
- Implementation choices the model should make itself — this is a review, not consulting.

### How to ask

Tool: `AskUserQuestion` (declared in both skills' `allowed-tools`; a run that cannot reach it is a broken skill, not a reason to skip the phase). Hard limits:

- **Maximum 4 questions** per run. If more than 4 ambiguities surface — rank by impact on Critical/High findings and keep the top 4. The rest are decided by the model itself and flagged `unconfirmed-by-author` in `decisions.json`, with the consequences of §If the user cancels AskUserQuestion.
- **2–4 answer options** per question. All options must be meaningful and mutually exclusive. **Forbidden:** options like "use your judgement", "don't know", "you decide", "doesn't matter". If the model can't formulate 2+ concrete options, there was no real question.
- The `question` text MUST name the dependent finding. Template: "<core ambiguity>. Affects: <candidate finding with file:line>."
- `multiSelect: true` — only if the choice is genuinely not mutually exclusive. Default `false`.
- `header` — short label (≤ 12 chars) capturing the fork.
- Question and options are written in Russian — user-facing output (`common.md` language rule).

### How to use the answers

- **Deep/final**: inject answers into the common instructions block of EVERY agent (after "Before starting analysis", before the specialization). Format: "Author clarifications:\n- Q: <question>\n  A: <selected option>".
- **Quick**: apply the answers to the reading agent's candidates before the verify pass picks its survivors.
- Every finding an answer affected gets the `clarified` flag in `decisions.json`; `render` puts `[clarified]` in its Issue cell.
- An answer that **eliminates** a finding → its fate is `eliminated_by_author`. It appears nowhere in the report body; the Sanity Check counts it.
- An answer that **changes** severity → the new grade goes into `decisions.json` → `severity`.
- There is NO separate "User answers" section in the report. Answers are part of the process, not an output artifact.
- **Exception — an answer that does not follow from the code.** If the author had to explain something a reader of the codebase could not have derived, that answer is itself a knowledge gap: feed it into item 7a as a candidate (subject to the same gate and cap). The answer's content lands in «Знания без дома» as the proposed one-sentence body, not as a record of the Q&A.

### If the user cancels AskUserQuestion

If for any reason at least one of the asked questions has no answer (timeout, cancel) — proceed without the answer. Silence is not an answer: it neither drops a dependent finding nor rescues one, whatever its severity. The finding is flagged `unconfirmed-by-author` and then treated as if nobody had asked; `render` refuses that flag together with the fate `eliminated_by_author`. In deep / final the confidence bar reads the number the finding had without the flag — under it, the finding is cut and named like any other; at or above it, it stays, and `render` only lowers the number a Critical/High one shows (`UNCONFIRMED_CAP` in `scripts/review_run.py`).

## Adversarial verify pass (all modes)

A reviewer's own confidence is self-reported — a hallucinating pass hallucinates its confidence
too — so the only thing separating a Critical worth acting on from a plausible sentence is an
independent reader told to knock it down.

### When it runs

On **every surviving Critical and High** — in deep / final those that clear their confidence bar, in final
also its self-check (`review2-full` Step F3), in quick after the self-refutation re-read — and on **every BROKEN verdict** of a hypothesis checker
(`hypotheses.md`), whatever severity the checker gave it. Medium and Low findings never enter it
and carry neither `[verified]` nor `[unverified]`: there the verification costs more than the
finding is worth.

A BROKEN verdict needs the checker's answer first, so the pass runs in waves (`/review2` and
`/review2-full` each list theirs): skeptics on findings go out together with the checkers, skeptics
on BROKEN go out after the last checker returned. `render` refuses a BROKEN no skeptic saw.

**Zero survivors and no BROKEN → the pass does not run and costs nothing.** That is the common case
on a small diff; `render` still prints the verification line.

**Exempt: every item 7 finding**, 7a/7b/7c alike. A code skeptic cannot refute a
claim about what `docs/` does or does not say; their verification is the docs
Grep the checklist mandates, and one arriving without the grep result is dropped
rather than verified. Final's DEBATE entries are exempt on different
grounds — they are questions for the author, not claims to check.

### How it runs

Group the targets by file; spawn one skeptic per group:

```
Agent(subagent_type="reviewer", model="opus", prompt=<skeptic prompt>)
```

Skeptics run on the strong model at effort `high`: refutation decides what the
author acts on and needs the strongest model, not its deepest search. The
`reviewer` profile fixes that effort and omits the CLAUDE.md chain, which the
digest in the prompt replaces (`~/.claude/docs/subagent-routing.md`). On
`Agent type 'reviewer' not found` — a session opened before the profile existed —
re-dispatch per that file's §Fallback. Cap 8 groups per wave in deep / final, 4 in
quick — whose candidate set is smaller by construction. Over the cap, merge the
smallest groups.

In quick the digest is the reading agent's, returned in its envelope
(`common.md` §Project contract): the main session never builds one, and a
skeptic dispatched without it would review against rules nobody read.

Skeptic prompt, per target in its group:

````
You are a skeptic. Your job is to REFUTE this review finding, not confirm it.
Read the actual files (full files, not the diff), Grep for the symbols involved,
check for existing guards/tests/callers that make the claimed problem unreachable
or already handled. Where the claim is about what runs and in which order, follow
the runtime path into the framework and library code — a declaration read on its
own does not settle it. Read only: never execute the project's code, its tests or
the finding's recheck command.

Project digest — the project's rules; you do not load its CLAUDE.md:
{digest}

Targets — for each: {target id} — {file:line} — {issue} — proposed fix: {fix} — severity: {severity}
(a hypothesis target also carries the checker's evidence: {evidence}, and its sibling_files)
Contract sibling (only when a target has sibling_files): {name} at {clone}, ref {ref} = sha {sha}

A target with `sibling_files` crosses into the sibling repository: its consumer or producer lives
there, not here, so not finding it in this repo refutes nothing. Read the sibling only at the
recorded sha — `git -C {clone} show {sha}:<path>`, `git -C {clone} grep -n <text> {sha} -- <path>`
— never its working tree, and cite it as `{name}@{ref}:<path>:<line>`; a sibling path cited any
other way does not count.

Verdict per target, with evidence (file:line you checked):
- REFUTED: <why the problem does not exist / is unreachable / is already covered>
- CONFIRMED: <the concrete path or input that triggers it>
- UNVERIFIABLE: <what you could not establish and why>

Judge the severity too, by the levels in ~/.claude/skills/review2/references/report.md
§Finding fields (Grep `^Criticality levels`); set `severity` (Critical | High | Medium | Low
— no other word) only when you would grade it differently.
Default to REFUTED if the evidence is ambiguous — a false Critical costs the
author more trust than a missed Medium.

If refuting the stated reason shows a different real defect beside it, report that
one under `findings` with every field of a finding: id, severity, file, line, sites,
issue, fix, conditions, why_tests_miss, recheck (a command), semantics, security.

Write the verdict reasons and finding texts in Russian; identifiers, paths and
technical terms stay in latin script. They land in the report verbatim. Before
writing them, Grep `^### ` in ~/.claude/rules/response-style.md for the line numbers and
Read only its §Register, §Terminology and §Syntax, with `offset` and `limit`.

Final message — this envelope and nothing after it:
```json
{"verdicts": [{"target": "reader-1:C1", "verdict": "CONFIRMED|REFUTED|UNVERIFIABLE", "evidence": "…", "severity": null}],
 "findings": []}
```
````

`{target id}` is the finding's run id (`reader-1:C1`, `bug-hunter-2:B3`) or the hypothesis id
(`H4`) — `render` joins verdicts to targets by it, and an id retyped differently leaves the target
unverified. An over-graded finding is a defect in the review: a Critical the author opens and finds
to be a coverage gap teaches them to skim the next one, which is why the skeptic judges severity.

### Waiting on the skeptics

Spawn every group of a wave in ONE message, then stop: each finished agent's report
arrives as a notification. Do not poll — an agent listing shows no progress, and
every poll re-sends the whole review context; never read an agent's transcript.

Save each report as `.review2-run/envelopes/skeptic-<n>.json` through `review_run.py envelope` the moment it arrives
(`report.md` §Run directory). Nothing is rendered until the last verdict is in.

A group that never reports, long after its siblings returned → record its dispatch
with `returned: false`; its findings stay without a verdict, and `render` names the
gap. Never invent the verdict.

### Verdicts

`render` applies them; the session only sets the fates `render` cannot infer. A verdict on a
BROKEN hypothesis follows `hypotheses.md` §Verdict transitions; the table below is for findings.

| Verdict | Finding |
|---|---|
| CONFIRMED | stays; `[verified]` |
| UNVERIFIABLE | quick: stays, `[unverified]`. deep / final: `render` caps the confidence (`UNVERIFIABLE_CAP` in `scripts/review_run.py`) at a number that clears the Critical bar of both modes and the High bar of neither — **so it cuts an UNVERIFIABLE High**, naming it in «Покрытие», and the session gives that finding no fate; a surviving Critical gets `[unverified]` |
| REFUTED | fate `not_a_problem`: out of the table, into «Что здесь НЕ проблема» with the skeptic's evidence |
| severity corrected | the skeptic's grade applies; the Sanity Check counts it — except that a security finding graded Critical/High by its author stays at least High ([ADR-009](../../../docs/adr/adr-009-security-row-floor-guards-the-human-stop.md)) |

**Why REFUTED never deletes — in any mode.** The skeptic is told to default to
REFUTED on ambiguous evidence, and no other finder makes up for a wrong refutation:
the finders are one model on one diff, and their errors are correlated
([ADR-001](../../../docs/adr/adr-001-deep-review-hypotheses-over-category-finders.md)).
So a refutation is shown with its evidence for the author to overrule in seconds,
never erased.

**A skeptic that improves a finding is the pass working, not failing.** Refuting
the stated reason while naming a real defect beside it is a frequent and valuable
outcome. The replacement arrives in the skeptic's `findings`, takes a fate like any
candidate, and the Sanity Check says it came out of a refutation. Do not discard it
for having arrived from the wrong direction.
