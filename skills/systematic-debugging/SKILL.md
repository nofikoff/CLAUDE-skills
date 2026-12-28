---
name: systematic-debugging
description: Use when encountering any bug, test failure, or unexpected behavior, before proposing fixes
---

# Systematic Debugging

## Overview

A fix is proposed only after its root cause is found and shown by evidence. A fix at the symptom leaves
the cause in place, and the next failure appears somewhere else.

## The Four Phases

The phases run in this order because each feeds the next. Depth follows the bug: an error that names
its own cause (a typo, a missing import) closes Phases 1-3 in one look, while a failure that crosses
components or has survived a fix gets each of them in full.

### Phase 1: Root Cause Investigation

**BEFORE attempting ANY fix:**

1. **Read Error Messages Carefully**
   - Don't skip past errors or warnings
   - They often contain the exact solution
   - Read stack traces completely
   - Note line numbers, file paths, error codes

2. **Reproduce Consistently**
   - Can you trigger it reliably?
   - What are the exact steps?
   - Does it happen every time?
   - If not reproducible → gather more data, don't guess

3. **Check Recent Changes**
   - What changed that could cause this?
   - Git diff, recent commits
   - New dependencies, config changes
   - Environmental differences

4. **Gather Evidence in Multi-Component Systems**

   **WHEN system has multiple components (CI → build → signing, API → service → database):**

   **BEFORE proposing fixes, add diagnostic instrumentation:**
   ```
   For EACH component boundary:
     - Log what data enters component
     - Log what data exits component
     - Verify environment/config propagation
     - Check state at each layer

   Run once to gather evidence showing WHERE it breaks
   THEN analyze evidence to identify failing component
   THEN investigate that specific component
   ```

   **Example (multi-layer system):**
   ```bash
   # Layer 1: Workflow
   echo "=== Secrets available in workflow: ==="
   echo "IDENTITY: $([ -n "${IDENTITY:-}" ] && echo SET || echo UNSET)"

   # Layer 2: Build script
   echo "=== Env vars in build script: ==="
   printenv IDENTITY >/dev/null 2>&1 && echo "IDENTITY in environment" || echo "IDENTITY not in environment"

   # Layer 3: Signing script
   echo "=== Keychain state: ==="
   security list-keychains
   security find-identity -v

   # Layer 4: Actual signing
   codesign --sign "$IDENTITY" --verbose=4 "$APP"
   ```

   **This reveals:** Which layer fails (secrets → workflow ✓, workflow → build ✗)

5. **Trace Data Flow**

   **WHEN error is deep in call stack:**

   See `root-cause-tracing.md` in this directory for the complete backward tracing technique.

   **Quick version:**
   - Where does bad value originate?
   - What called this with bad value?
   - Keep tracing up until you find the source
   - Fix at source, not at symptom

### Phase 2: Pattern Analysis

- Find working code in the same codebase that is close to the broken path, and list what differs.
- The code follows a library or a reference pattern → read the part of the reference it relies on before
  changing how it is used.

### Phase 3: Hypothesis and Testing

- State one hypothesis with its reason: "X is the root cause because Y".
- Test it with the smallest change that can refute it, one variable at a time. Refuted → revert that
  change before testing the next hypothesis.
- Nothing left explains the evidence → say what is not understood and which data is missing, instead of
  proposing a fix.

### Phase 4: Implementation

**Fix the root cause, not the symptom:**

1. **Create Failing Test Case**
   - Simplest possible reproduction
   - Automated test if possible
   - One-off test script if no framework
   - MUST have before fixing
   - Write it BEFORE the fix and watch it fail — a test that has never been red proves nothing

2. **Implement Single Fix**
   - Address the root cause identified
   - ONE change at a time
   - No "while I'm here" improvements
   - No bundled refactoring

3. **Verify Fix**
   - Test passes now?
   - No other tests broken?
   - Issue actually resolved?
   - Use the `verification-before-completion` skill before claiming success

4. **If Fix Doesn't Work**
   - STOP
   - Count: How many fixes have you tried?
   - If < 3: Return to Phase 1, re-analyze with new information
   - **If ≥ 3: STOP and question the architecture (step 5 below)**
   - DON'T attempt Fix #4 without architectural discussion

5. **If 3+ Fixes Failed: Question Architecture**

   **Pattern indicating architectural problem:**
   - Each fix reveals new shared state/coupling/problem in different place
   - Fixes require "massive refactoring" to implement
   - Each fix creates new symptoms elsewhere

   **STOP and question fundamentals:**
   - Is this pattern fundamentally sound?
   - Are we "sticking with it through sheer inertia"?
   - Should we refactor architecture vs. continue fixing symptoms?

   **Discuss with your human partner before attempting more fixes**

   This is NOT a failed hypothesis - this is a wrong architecture.

## When Process Reveals "No Root Cause"

If systematic investigation reveals issue is truly environmental, timing-dependent, or external:

1. You've completed the process
2. Document what you investigated
3. Implement appropriate handling (retry, timeout, error message)
4. Add monitoring/logging for future investigation

**But:** 95% of "no root cause" cases are incomplete investigation.

## Supporting Techniques

These techniques are part of systematic debugging and available in this directory:

- **`root-cause-tracing.md`** - Trace bugs backward through call stack to find original trigger
- **`defense-in-depth.md`** - When a second check beside the fix at the source is worth adding
- **`condition-based-waiting.md`** - Replace arbitrary timeouts with condition polling
- **`find-polluter.sh`** - Run test files one by one to find which leaks state (`TEST_CMD` selects the runner)

---

## Local wiring

Upstream above are Phases 1 and 4, "No Root Cause" and Supporting Techniques, with small changes; the
Overview, the lead of the Four Phases and Phases 2-3 are local text. Every difference is listed in
`~/.claude/vendor/superpowers/UPSTREAM.md`. This section is local.

**Phase 3 output is labelled** with the diagnosis labels of `~/.claude/rules/epistemic.md`
(`VERIFIED:` / `HYPOTHESIS:`). A hypothesis stated without its label reaches the user as a finding, and that is how a guess ends up
quoted back as fact a week later.

**The reproduction obeys the repo's test policy.** Where a repo forbids the cheapest reproduction —
a read-only test policy, no DB writes, no live external calls — the answer is a mocked test or a
one-off script, never a relaxation of the policy for the duration of the bug. Check the repo's
`CLAUDE.md` before writing the failing case.

**Phase 4.5 is a design decision, not a bigger fix.** Three failed fixes means the shape is wrong,
and a wrong shape is agreed before it is built: take the redesign to `/brainstorming`, which
classifies it and decides whether it needs a package and an ADR (`~/.claude/CLAUDE.md` §Code Quality
Philosophy). Do not open a fourth fix and do not start the rewrite in the debugging session.

**What survives the fix goes by genre, and only if it is not already in the diff.** Where each genre
lives is read from the genre table in the repo's own `CLAUDE.md`, never assumed; no such table → the
Receivers table in `~/.claude/skills/docs-for-agents/SKILL.md` §Deletion rules. The commit message is
not that record.

**Not the same skill as `/review2`.** This one starts from a symptom you already have; the review
looks for symptoms nobody has hit yet.
