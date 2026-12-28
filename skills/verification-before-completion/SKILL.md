---
name: verification-before-completion
description: Use when about to claim work is complete, fixed, or passing, before committing or creating PRs, and before accepting a subagent's report that it finished - requires running verification commands and confirming output before making any success claims; evidence before assertions always
---

# Verification Before Completion

## The rule

A claim that work is complete, fixed or passing rests on the output of a command that proves it, and
the report names the command and its result.

- The run covers the state being claimed: it happened after the last change that can affect it. Nothing
  changed since → that output still stands, and the command is not run again.
- Run the whole command, then read its exit code and failure count.
- The output contradicts the claim → report what it showed instead of the claim.

## Common Failures

| Claim | Requires | Not Sufficient |
|-------|----------|----------------|
| Tests pass | Test command output: 0 failures | A run from before the last change, "should pass" |
| Linter clean | Linter output: 0 errors | Partial check, extrapolation |
| Build succeeds | Build command: exit 0 | Linter passing, logs look good |
| Bug fixed | Test original symptom: passes | Code changed, assumed fixed |
| Regression test works | It fails with the fix reverted and passes with the fix restored | Test passes once |
| Agent completed | VCS diff shows changes | Agent reports "success" |
| Requirements met | Line-by-line checklist | Tests passing |

---

## Local wiring

Upstream is the table above, two rows reworded (tests, regression test), and the frontmatter `description`, which
adds "and before accepting a subagent's report that it finished". "The rule" replaces upstream's own
sections (`~/.claude/vendor/superpowers/UPSTREAM.md`). This section is local.

**Find the commands, don't assume them.** The verification command is whatever THIS repo runs —
read its `CLAUDE.md`, `Makefile`, `composer.json` scripts or `package.json` scripts before claiming a
gate is green; the run that closes a feature is the one in Docker (`~/.claude/CLAUDE.md` §Testing).
A repo that gates on three things (tests, static analysis, style) is not verified by one of them.

**Where it attaches:**

- **Before `/commit`**, not after. A commit is a completion claim in the imperative mood.
- **`/orchestrate-plan`**: the `implementer` envelope listing step completions is a *claim*. The
  commits it points at are the evidence — `git log` and the diff, per step, before marking the
  bundle done and before dispatching the next one.
- **Any `Agent` result.** A subagent that reports success and a subagent that reports success
  while having written nothing are indistinguishable from the report alone.
- **A finished plan step or `tasks.md` item.** Its `Done when` clause names the evidence; run it.

**Not a review.** This skill only refuses unevidenced claims. Whether the code is *right* is
`/review2` / `/code-review`; a green suite satisfies this gate and says nothing about that one.

**Not replaced by the wording rule.** `~/.claude/rules/response-style.md` §Register asks to
say what was done and what was verified, without grading your own work; that governs the wording, this
governs the claim. «Тесты проходят» satisfies the first and still needs the evidence the second demands.
