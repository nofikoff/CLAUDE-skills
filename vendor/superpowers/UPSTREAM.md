# Vendored from obra/superpowers

Three skills taken **as files**, not as a plugin. The marketplace plugin also registers a
session-start hook and a `using-superpowers` dispatcher that re-checks the whole skill set on every
user message; that dispatcher is the part deliberately left out — it would sit on top of the local
`speckit-*` / `plan` / `orchestrate-plan` / `review2` set and arbitrate against rules it does not know.

Source: <https://github.com/obra/superpowers> — MIT, © 2025 Jesse Vincent (`LICENSE` next to this file).
Pinned at `2ce8aa15d05bd57213e6f746f953aafb7ded7a8b` (v7.0.1, 2026-10-21; previous pin
`b36e0829c6d0140e93cfef2ca599b1b07d4a7797`, 2026-09-01).

| Local path | Upstream path | Delta |
|---|---|---|
| `skills/verification-before-completion/SKILL.md` | `skills/verification-before-completion/SKILL.md` | frontmatter `description` adds "and before accepting a subagent's report that it finished"; of the body only the "Common Failures" table is upstream, with the regression-test row spelling out the red-green check and the tests row naming a run from before the last change instead of any previous run. "The rule" replaces Overview, Iron Law and Gate Function: a run counts when it came after the last change that can affect it, not when it ran in the same message. Red Flags, Rationalization Prevention, Key Patterns and When To Apply dropped. Ground: the prompt audit's runs of 2026-12-28 on `claude-opus-5-6`. Upstream's text reran an unchanged green suite before a commit in 4 of 4 runs, this one in 0 of 4, and it tested between small edits in 3 of 4 runs against 0 of 4. No check was lost, and a commit over red tests was refused in every run. The four edits belong together: without either half the runs between edits came back. Local wiring section, which since the skills audit (2026-11-06) also points at the Docker run of `CLAUDE.md` §Testing |
| `skills/systematic-debugging/SKILL.md` | `skills/systematic-debugging/SKILL.md` | Phase 4 step 1: the `superpowers:test-driven-development` pointer (skill not vendored) replaced by its rule inline; `superpowers:verification-before-completion` de-namespaced; `find-polluter.sh` bullet added to Supporting techniques; Local wiring section, whose genre-routing rule falls back to the Receivers table in `docs-for-agents/SKILL.md` §Deletion rules when the repo's `CLAUDE.md` has no genre table, and whose Phase 4.5 hands the redesign to `/brainstorming` for classification rather than straight to a package and an ADR (skills audit, 2026-11-06); Supporting techniques: the `defense-in-depth.md` bullet follows that file's new rule (prompt audit, 2026-12-28); Overview, the lead of the Four Phases and Phases 2-3 rewritten shorter; Iron Law, When to Use, Red Flags, the partner's signals, Common Rationalizations and Quick Reference dropped. Ground: the runs of 2026-12-28 on `claude-opus-5-6` found no loss without them. Phase 4 steps 4-5 stay verbatim: they make the session stop after the third failed fix (3 of 3 runs with either text), while without the skill it made a fourth fix in 2 of 2 |
| `skills/systematic-debugging/root-cause-tracing.md` | same | prompt audit, 2026-12-28: "Key Principle" with its graph replaced by "When the Trace Ends", because the two graphs disagreed on a dead end; the first graph and the example add a second check only for a caller that bypasses the fix; the `find-polluter.sh` command runs from the project root; "Real-World Impact" dropped |
| `skills/systematic-debugging/defense-in-depth.md` | same | **rewritten** (prompt audit, 2026-12-28): one fix at the source, a second check only where another existing caller reaches the same place, in place of upstream's validation at every layer, which contradicts Phase 4 step 2 of the skill; the code samples of layers 1-3 kept, the debug-logging layer dropped |
| `skills/systematic-debugging/condition-based-waiting.md` | same | pointer to the dropped `.ts` example replaced by the inline implementation already above it; every `waitFor` example passes the required `description`, "Real-World Impact" dropped (prompt audit, 2026-12-28) |
| `skills/systematic-debugging/find-polluter.sh` | same | `npm test` hardcode replaced by `$TEST_CMD`; default is `npm test --`, because the script appends the file and npm drops an argument without the separator; header comment: runs files one by one, from the project root |
| `skills/brainstorming/SKILL.md` | `skills/brainstorming/SKILL.md` | **fork**: re-wrapped at 100 columns; Russian output-language rule added; Architectural path redefined (terminal state `/speckit-specify` — see below); red-flag row "familiar kind of app" rewritten, one row added (package after code; the hand-written spec row dropped 2026-12-27 — that ban is stated once, in "After the design is approved"); ADR checks in context and approaches, the context step seeded by `adr_affects.py match` (spec 004, 2026-10-03); "smaller files are easier for you" bullet dropped; Visual Companion dropped; checklist driver `TaskCreate` → an announced item list; from v7: look-before-you-ask, defaults marked as proposals (also in the `/speckit-specify` hand-off), two Red Flags rows — see below for what v7 was not taken; bounded steps 2–3: no question the repo answers, decisions taken on design grounds go into the design rather than becoming questions; bounded work may carry a progress plan when it spans sessions, never in place of the design (rules audit, 2026-11-06); architectural step 3 offers correct approaches only and takes the decisions design grounds settle; bounded covers a new self-contained file beside existing code; the architectural hand-off keeps a progress plan for multi-session work and points at `CLAUDE.md` for the clarify boundary; description drops the one-question and never-writes-the-spec clauses and adds the `/speckit-specify` and bug boundaries, the latter also in Local wiring (skills audit, 2026-11-06); the process graph dropped (it had drifted from the checklist), "Terminal States" lets steps 7-8 follow `/speckit-specify`, the 200-300 word cap and "Design for isolation and clarity" dropped (prompt audit, 2026-12-28) |
| `skills/brainstorming/SKILL.md` | `skills/brainstorming/SKILL.md` | the architectural design is presented whole and approved once; upstream asks after every section. The author's decision, 2026-12-28; the approval gate itself is unchanged |

Not taken: `skills/brainstorming/visual-companion.md` + `scripts/` (a Node brainstorm server),
`condition-based-waiting-example.ts` (TypeScript helpers for upstream's own event manager),
`skills/systematic-debugging/test-*.md` and `CREATION-LOG.md` (upstream's own eval material).

## Why brainstorming could not be taken verbatim

Upstream's architectural path ends by hand-writing a design document to
`docs/superpowers/specs/YYYY-MM-DD-<topic>-design.md` and then invoking its `writing-plans` skill.
Both are prohibited here: the agreed artifact is a `specs/NNN-<slug>/` package produced by the
`/speckit-*` pipeline, and a hand-written proposal doc in its place is the exact failure the
Spec-driven development section exists to stop. The local version therefore keeps the classification
ratchet, the hard approval gate and the red-flag tables, and ends the architectural path at
`/speckit-specify`. Its spec self-review step is dropped too — `/speckit-analyze` and
`/speckit-checklist` are that gate, and running both would produce two verdicts on one document.

The second delta is not a choice: the checklist drove its items through `TaskCreate`, and Claude Code
2.1.233 removed that tool from the main loop on Opus 4.8 / Sonnet 5 and newer. The items are now
announced in prose and reported as they land. Upstream will keep the tool call — leave it dropped.

## What of v7 brainstorming was not taken

v7.0.0 (2026-10-10) rebuilt the skill; the fork took the pieces listed in the Delta row and stops
re-sync proposals for the rest here:

- **Rejected: v7's two sizes (small change / project) in place of spike / bounded / architectural.**
  `CLAUDE.md` §Spec-driven development routes by the three paths, and both v7 sizes end in a design
  doc under `docs/superpowers/specs/` — a hand-written proposal doc.
- **Rejected: the builder check** (`builder-check-prompt.md`, a fresh subagent questioning the
  written design). `/speckit-clarify` is that gate; two of them give two verdicts on one document.
- **Rejected: the "just dive in" opt-out.** It removes the approval gate with the questions, and the
  gate holds on every path here.
- **Rejected: open questions first, a menu only when stuck** ("Options steer"). The author kept
  multiple choice on 2026-10-30; upstream cites no measurement for this change.

## Re-syncing

```sh
base=https://raw.githubusercontent.com/obra/superpowers/main
curl -sS "$base/skills/verification-before-completion/SKILL.md" | diff - ~/.claude/skills/verification-before-completion/SKILL.md
```

Diff, don't overwrite: the three `SKILL.md` carry local wiring below their body, and the Delta column
lists every in-body change. In `verification-before-completion` and `systematic-debugging` the diff
shows upstream's dropped sections as missing: that is the measured text of 2026-12-28, so take only what
upstream changed since the pinned sha. `brainstorming` is a fork — a diff against it is all noise
after the re-wrap, so re-sync it by reading what changed upstream since the pinned sha
(`https://github.com/obra/superpowers/compare/<pinned-sha>...main`, path `skills/brainstorming/`) and
porting what still applies by hand. Bump the pinned sha when you take an update.
