# review2 — canonical checklists (items 5–8)

CANONICAL. Read by both skills: `/review2` applies these items inside its single
pass, `/review2-full` pastes them **verbatim** into agent prompts (which agent
gets which item: `review2-full` Step 1).

**The numbering is a cross-file contract.** "item 7c" and "item 8" are cited as
addresses from both `SKILL.md` files, so the items are headings — not an ordered
list, which markdown renumbers on render. Renumbering a heading breaks two skills
at once.

---

## 5. Comment hygiene

The digest's comment rules (`~/.claude/CLAUDE.md` §Code Comments, copied into it by
`common.md` §Project contract item 8): every bullet there is a test a comment must
pass, and a comment that fails one is a finding. On top of it:

- No rot-prone references:
  * task / PR / branch: "TASK-396", "branch revert-…", "2026-05-14"
  * spec sections: "§8", "Spec §2.1.3", "FE TZ §2.2.1", "ADR-026"
  * `file:line` refs into other files: "(see http-client.ts:53-66)"
- No section dividers (─── tire art ───) inside functions.
- **A comment asserting the code's behavior is a claim under review, not
  evidence.** "Grouped the same way as the report export", "read on open, not on
  every change", "both reads go through cellKey()" — each of those reads as a
  test case and gets checked: open the neighbouring file the comment compares
  against; walk the second path it declares covered; do the arithmetic if it
  names a number. Two frequent failures: the claim is true of the author's
  intent but not of the code as written; the claim is true of the adjacent
  scenario while the one that actually bites goes unmentioned. A false claim is
  worse than no comment — the next reader takes it for proof and stops looking.
  Corollary, binding on every category: **a docblock is never evidence that its
  dimension is closed.**

What NOT to touch:

- JSDoc / TSDoc for public API.
- Tooling directives (`@ts-expect-error`, `eslint-disable`, `prettier-ignore`).
- Comments in i18n files carrying interpolation examples.

## 6. Test quality

Flag tests that assert nothing meaningful.

Examples below use JS/vitest syntax — map the patterns to the project's
stack. PHPUnit/Mockery equivalents: `createMock()` + `expects($this->once())
->with(...)` = mock-it-all (A); asserting Eloquent/framework behavior =
assert-framework (B); `mockResolvedValue`/`willReturn` echoed in the
assertion = tautology (E); data providers = `test.each`.

A. **Mock-it-all**: test mocks a dependency, then asserts the mock was
   called with those same arguments. Tests the mock, not the code.
     // smell:
     const spy = vi.spyOn(store, 'fetch')
     component.refresh()
     expect(spy).toHaveBeenCalledWith(payload)

B. **Assert-framework**: test verifies Vue/React/Pinia/fetch behavior
   instead of project code.
     expect(ref(0).value).toBe(0)                     // tests Vue
     expect(typeof user.name).toBe('string')          // tests TS

C. **Snapshot padding**: `toMatchSnapshot()` on trivial markup where
   the snapshot is rewritten on every edit without anyone actually
   reviewing the diff.

D. **No-throw asserter**: test with no explicit assert — just calls
   a function and hopes it doesn't throw. Must have `expect(...)`
   asserting concrete output / state / side-effect.
     it('renders', () => { mount(Component) })       // smell

E. **Tautology**: expectation derives from a mock the test itself
   set up with the same value.
     mockedRepo.list.mockResolvedValue([{ id: 1 }])
     const result = await service.fetch()
     expect(result[0].id).toBe(1)                     // tests mockResolvedValue

F. **Constant assertions**: `expect(MAX_LIMIT).toBe(100)` — pins a
   literal with no behavioral context. If the constant changes, the
   test changes with it — zero protection.

G. **Implementation peeking**: test reads private state (internal
   ref, private method) instead of the public contract. Breaks on
   any refactor without a behavior change.

H. **All-paths-same-expectation**: 5 `it()` with different inputs and
   identical `expect(result).toBeDefined()` — that's one
   `describe.each`, and probably redundant.

I. **Coverage padding**: test added for % coverage, with no business
   invariant or regression statement. If you cannot describe the
   subject in one sentence, the test isn't needed.

What is **OK** (not a false positive):

- Boundary mock tests: verifying our code calls SDK/HTTP with the
  correct payload — valid, system boundary.
- Smoke "component mounts" — valid if it catches real template/
  injection errors; flag only if no meaningful tests sit next to it.
- Parameterised `test.each` with different expectation per case — not (H).

## 7. Knowledge capture & docs value

Runs in every mode (quick / deep / final).

Two directions. Both answer the same question: after this change is merged
and the ticket is closed, what does the next reader have to re-derive or
re-litigate?

### 7a. Knowledge with no home

Sources to read (beyond the diff itself):
- commit messages on the branch (branch scope: already in `git log`);
- `.md` files inside the diff;
- WHY-comments the diff adds;
- answers from the clarification phase (see that section).

Detectors — each is mechanical, not a matter of taste:
- a rationale lives in a commit message but nowhere in the code or
  `docs/`;
- a new boundary is introduced: a dependency in the manifest, a new
  global/module-level singleton, a second source of truth, a changed
  API wire shape;
- a rejected alternative is visible in the branch history (rewritten
  approach, revert, a deleted implementation) — someone will re-propose it;
- a magic constant (timeout, retry count, page size, threshold) whose
  justification is not adjacent to it;
- a workaround for an external library/browser/backend bug;
- an answer the author gave during clarification that does not follow
  from the code;
- **a principle spread across N call sites that no single comment states
  as a rule** — each site explains its own case correctly, and nobody
  says "every site does this, and here is why the obvious shortcut is
  not enough". The next author writes site N+1 having read only their
  own. This one survives even a heavily commented codebase, because a
  local WHY cannot carry a rule that is about the set;
- **a fact whose source is outside the repo** — a measurement, an
  agreement with another team, a vendor limit. The comment states the
  number; nothing states who established it, when, or what would make it
  stale. Worth a home the day someone asks "is it still twice?".

Every finding MUST name the home. Use the repo's own layout (read
CLAUDE.md); the default mapping:

| Knowledge | Home |
|---|---|
| A decision that closes off an alternative (dependency, boundary, protocol, rejected option) | `docs/adr/` — a new numbered ADR |
| A long-lived contract (subsystem behavior, API contract, migration rules) | `docs/specs/` |
| A rule binding on future code (invariant, convention) | CLAUDE.md |
| A deliberate compromise with a known lifetime | `docs/techdebt/` |
| Why this particular line is the way it is | a WHY comment in place |
| What was done and how it was checked | PR description — dies with the ticket, and that is correct |

**Gate (mandatory, applied by you before the finding is written down).**
A proposal is admissible only if ALL THREE hold:
1. **the next reader will not arrive at this file.** The knowledge is
   addressed to someone searching `docs/` or reading a spec — not to
   someone who already opened the module. "Not in the code" is the wrong
   test and lets in everything; the right one is where the question gets
   asked from;
2. someone will actually ask again, or re-propose the rejected option;
3. you can name the exact home AND write the one sentence that would go
   in it.

**Hard exclusion, checked first.** Anything already explained by a
comment next to the code is NOT a 7a finding — ever, whatever the other
conditions say. A well-commented diff produces almost no 7a items, and
that is the correct outcome, not a reason to relax the bar. If a doc
nonetheless disagrees with that code, the finding is drift → item 7c,
which is a different claim with a different fix (edit the doc, not write
a new one). Reporting drift as a knowledge gap proposes creating what
already exists.

Anything else — drop it yourself. Wording like "worth documenting",
"might be useful later", "for the team" without a named home is not a
finding. **Hard cap: 3 proposals per review.** Over the cap, keep the
ones whose loss is most expensive and drop the rest silently.

**Verification for 7a is a grep, not a re-read.** Before proposing any
document, Grep `docs/adr/`, `docs/specs/`, `docs/techdebt/` and CLAUDE.md
for the terms of the finding and state in `fix` that you found nothing
(«в docs не найдено: <terms>»). A proposal for something already written
is the most expensive false positive in this category — it teaches the
author to skip the section.

### 7b. Docs written inside the diff

`.md` files in the diff are reviewed as requirements, not as prose — the test is
whether the text is written well, not whether the feature works:

- Unquantified claims: "fast", "secure", "robust", "scalable" with no
  measurable criterion → `[Ambiguity]`.
- Unresolved placeholders: TODO, TBD, `???`, `<placeholder>` → `[Gap]`.
- A statement that contradicts another doc or the diff → `[Conflict]`.
- An unvalidated assumption stated as fact → `[Assumption]`.
- **No value**: the doc retells what the code says, restates a rule that
  already lives in CLAUDE.md / an ADR / a sibling doc, or explains a WHY
  already written at its canonical home. One rationale, one home — the
  rest are pointers. A doc that adds no knowledge reads to a reviewer as
  accidentally committed.
- Wrong home: a decision written into a spec, a contract written into an
  ADR, a ticket-lifetime note committed as a long-lived reference.

### 7c. Docs drift — code and an existing document disagree

CANONICAL copy; deep's Agent 2 reports into this item rather than keeping its
own. In a codebase that comments its WHY properly this is the category that
actually fires, and 7a is the rare one — expect that ratio, do not force
findings into 7a to fill it.

Three shapes, all requiring a pointer to the exact doc line:

- **Contradiction**: the doc states X, the diff makes X false. The doc is
  now actively misleading — worse than silence, because the reader who
  went to `docs/` instead of the code gets a confident wrong answer.
- **Half a rule**: the doc describes one branch of a rule the diff has
  just generalised (or split), so a reader applies it to the wrong half.
- **Stale by omission**: a renamed flow, a removed constraint, a changed
  contract — nothing in the doc is false sentence by sentence, but it
  describes a system that no longer exists.

The fix is always an edit to the named document, never new code and never
a new document. State which line, what it says now, and what it has to
say — one sentence each. A drift finding without the doc's file:line is
not a finding.

Grep the same way 7a does before claiming drift: a doc that already
covers the new behavior elsewhere in the file is not drift.

No cap of 3 here — that one is 7a's, and it exists because proposing new
documents is what turns into bureaucracy. Drift is bounded by how many
documents the diff actually invalidated; report each one.

### Constitution authority

A rule already fixed in CLAUDE.md / an ADR / `docs/specs/` is non-negotiable
inside a review: the fix is the code — never a dilution, reinterpretation, or
silent edit of the rule. Changing the rule is a separate, explicit act. That
settles which side is fixed, not how severe the conflict is: the severity comes
from the criticality levels of `report.md` §Finding fields, where a broken
contract is Critical and a style, comment, language or process rule is graded by
its effect. Corollary: an edit that changes what an **Accepted** ADR decides,
instead of superseding it with a new one, breaks a contract.

Criticality for item 7:
- **Critical** — code that breaks a contract fixed in a document; an edit that
  changes what an Accepted ADR decides.
- **High** — a decision closing off an alternative, landing with no home;
  drift of the contradiction shape (the doc now states something the diff
  made false); a doc in the diff that contradicts another doc.
- **Medium** — drift of the half-a-rule shape; an unquantified/ambiguous
  claim in a new doc; a contract worth a spec that lives only in a
  commit message.
- **Low** — stale-by-omission drift; a doc duplicating an existing
  rationale; wrong home.

## 8. Orphan declarations — the reverse direction

Almost every check runs code → declaration. Invert it: for every symbol the diff
declares or leaves declared, ask who reads it. One grep round, fully
stack-independent; it catches exactly what no linter sees, because the
declaration and its consumer live in different files.

Targets: an export from a module's public API; a translation key; a CSS class or
BEM element; a config key, an env var, a feature flag; a route, event, queue or
channel name; an enum member with no branch anywhere; a parameter nobody passes;
a DTO field nobody reads.

The most common source is a rename inside this same diff: the consumer was
rewritten, the declaration stayed. What is NOT a finding: names assembled
dynamically (``t(`domain.${key}`)``, computed classes and keys); a package's
public API whose consumer lives outside the repo; framework conventions where the
call goes by name (routes, lifecycle hooks, DI providers, migrations). Grep for
dynamic assembly before declaring a symbol dead — it is the only way to be
expensively wrong here.

Criticality: **Medium** when the dead declaration misleads the reader or drags
code along with it (an orphaned export with an implementation); **Low** for a
lone key or class.
