---
name: review-fix
description: Apply a code review to the code — every finding of the latest review in this session (/review2, /review2-full, /code-review, /simplify, /security-review, or findings stated in plain conversation), fixed and tested. Edits documents only when the author asked to bring the MR to merge, and never a plan; applying a /plan review is /plan-fix. Use when the user runs /review-fix or /review-fix <scope hint> after a code review in the same conversation.
---

# Review-Fix Skill

**Argument:** optional scope hint. Bare `/review-fix` → fix every finding from the latest code review this session. Pass a hint to narrow (e.g. `критические`, a filename, a finding number) or to disambiguate when several reviews ran.

**Output language: Russian** for all user-facing text. Identifiers, file paths, framework/library names, and code keep their original form.

**Not the orchestrated path.** `/orchestrate-plan` R3 never calls this skill: it dispatches the `implementer` agent in its review-fix mode on «Сводная таблица» plus «Критические проблемы» when present (every row on the first attempt, Critical/High only after). This skill is the interactive half.

---

## 0. Locate the review + findings (code-only gate)

1. **Find the review.** Scan the current conversation for the most recent code-review output. Recognise any of:
   - `/review2` — the «Критические проблемы», «Улучшения», … sections and «Сводная таблица», recognized by name at any heading level. Both review skills write the report to a **file** and leave only a receipt in the chat, so the findings are read from the path that receipt names, not from the conversation.
   - `/review2-full deep` — the same report shape, plus the Agent and Confidence columns in the table.
   - `/review2-full final` — architecture/design findings (Архитектурный контракт — one informational line, not a finding; Границы слоёв, Дизайн API, Стоимость изменений, Упрощения, Доменная модель, Отказоустойчивость и наблюдаемость, Спорные предложения (DEBATE)).
   - `/code-review` — a `ReportFindings` result or a `### Code review — Found N issues` list.
   - `/simplify` — reuse / simplification / efficiency cleanups; it applies its own fixes, so take only what it left unapplied.
   - `/security-review` — findings on the current branch's pending changes.
   - Findings you listed in plain prose when the user asked for a review without a slash command.

   The **most recent** review of the current diff is authoritative; earlier passes are superseded. A re-review is only certain to come back to Critical/High (`review2/references/hypotheses.md` §Extraction rules, source 1), so an earlier finding that was neither applied, nor refuted, nor repeated is not worked, but the summary names it under «Пропущено» with the reason «не повторена последним review». Reviews of a *different* diff/branch are independent — one `/review-fix` run targets one review.
2. **Disambiguate.** If several distinct reviews are live and the argument doesn't pick one → ask the user which one. This is the skill's only question, and it comes before the enumeration (§2); after it there are no confirmations. Otherwise take the latest.
3. **Code-only gate.** If the conversation contains NO code review (only a `/plan` review, or nothing) → STOP with one line: «`/review-fix` работает только с review кода. В этой сессии его нет — сначала запусти review (`/review2`, `/code-review`, …).» Do NOT fall back to editing a plan. Do NOT invent findings that weren't raised.
4. Read the resolved scope's diff/files before editing so the fixes land in real code, not remembered code.

## 1. Parse the review into a work list

Extract every actionable finding, keeping its severity and its `file:line` + proposed fix. Sources map uniformly:

| Review shape | Findings to take |
|---|---|
| `/review2` or `/review2-full deep` sections + Сводная таблица | every row / bullet: Critical, High, Medium, Low, comment-hygiene, test-quality — rows made from hypotheses included. **Not** «Что здесь НЕ проблема» (what the review itself refuted or found decided), **not** «Покрытие», and **not** «Гипотезы» beyond the hypotheses that became table rows — a hypothesis outside the table is a verdict, not a defect to fix |
| `/review2-full final` sections + DEBATE | every F1–F7 row of Сводная таблица (an F7 row there is code that conflicts with a fixed rule: fixed in code, or — when it points at a document in the diff — taken per the §3 boundary); DEBATE entries flagged as forks (see §3) |
| `/code-review` ReportFindings / list | every finding |
| `/simplify`, `/security-review` | every finding the skill reported and did not already apply |
| prose findings | every issue you named |

**Scope = every finding.** Critical through Low, comment hygiene, test quality — all of it. Severity sets order (Critical first), not inclusion. A scope-hint argument narrows this set explicitly; without one, nothing is dropped.

**Out of scope unless the author asked to bring the MR to merge: «Знания без дома» and «Расхождение с документацией».** They propose document edits, and a document is the author's separate act (ADR-056). Not applied; each goes under «Требует решения автора» as a ready «было → станет» block with its `file:line`, so one word from the author applies it. With that request they join the work list, after every code finding (§3, «Bringing the MR to merge»).

**Out of scope: «Для соседнего репо».** Its blocks are contract defects whose fix lies in the sibling repository, or whose side the review could not establish (`review2/references/report.md` §What stays out of «Сводная таблица»); a fix here would bend this side's correct contract to the sibling's lag. Not applied; each block goes under «Требует решения автора» as it stands — the section's header line with the sibling, its ref and sha, then the block with its sibling `file:line`. A `[contract]` row of «Сводная таблица» is an ordinary finding of this repo and is fixed.

**Out of scope: «Старые ошибки вне diff».** Serious defects older than the diff, which no skeptic checked. Never fixed here, with a request to bring the MR to merge or without one; the summary names them in one line, and the author decides whether one becomes a debt entry.

## 2. Enumerate the scope first (visible scope)

Before any edit, print the enumeration — one line per finding, using the finding's own wording + its `file:line` so the mapping stays obvious. Order by severity. End it with **«Прогнать linter + тесты проекта»** (the mandatory verify item, §4). The enumeration is mandatory even for a single finding: it IS the visible scope that earns the skill its autonomy, so no approval gate follows it, and the only later stops are forks and false positives (§3) — reported, never asked. Work it in order, reporting each item as it closes (`~/.claude/CLAUDE.md` §Progress visibility). A sub-issue surfacing mid-fix is added to the enumeration, out loud, before you work it.

## 3. Fix every finding in the code

For each finding:

1. **Re-ground it in the actual code first.** Read the cited file/lines. A code review can be wrong — if re-reading shows the finding is a false positive or contradicts `CLAUDE.md`, do NOT apply it; note it under «Пропущено» in the summary with a one-line reason.
2. **Fix it the architecturally correct way** — the project's `CLAUDE.md` and `~/.claude/CLAUDE.md` §Code Quality Philosophy govern.
3. **Keep edits surgical.** Change what the finding points at; don't reflow untouched code or opportunistically refactor beyond the finding.
4. **Test where behavior changes.** If the finding is a bug/logic/contract fix, add or update a test that fails before and passes after. If the finding IS a test-quality issue, rewrite the test to a meaningful assertion (deletion is a last resort).
5. **A `[semantics]` or `[fix-unconfirmed]` row** is fixed only with a regression test that walks the execution path named in its «Как перепроверить» — the rule and why: `review2/references/report.md` §Finding fields.

**Boundary — code only, with one exception below.** `/review-fix` edits code and tests, never a plan or any other document: a document is what the code is checked against, and an agent editing both erases the discrepancy instead of the defect ([ADR-056](../../docs/adr/adr-056-review-fix-never-edits-the-oracle.md)). A finding "code contradicts document X" is fixed in the code; if you judge X wrong, that is a row under «Требует решения автора», never an edit of X. If a finding reads "the plan should…", that's out of scope — note it and move on. A table row whose only fix is a document edit — an Accepted ADR edited in place (`review2/references/checklists.md` §Constitution authority), a 7b `[Conflict]` in a `.md` of the diff — is in scope but not applied: it goes under «Требует решения автора» with its `file:line`, never silently dropped and never under «Пропущено» (it is not a false positive).

**Bringing the MR to merge.** When the author asked in this conversation to bring the MR to merge, the document findings are applied too: «Знания без дома», «Расхождение с документацией» and the table rows whose only fix is a document edit ([ADR-067](../../docs/adr/adr-067-review-fix-edits-documents-when-bringing-mr-to-merge.md), partly superseding ADR-056). A bare `/review-fix`, or a request to fix the findings, is not that request. The order and the limits:

- Code findings first, documents after them, in a commit of their own.
- Check each document finding against the code as it now stands. The document is out of date: it describes what the code did before a change nobody disputes → edit it. The document states a requirement or a decision and the code departs from it, so the document may be right and the code wrong → «Требует решения автора», as without the request.
- An Accepted ADR's decision is not rewritten in place, and an entry that would record a decision nobody has taken yet is not written: both go to «Требует решения автора». A plan stays with `/plan-fix`.

**Trade-off / DEBATE findings.** For a `/review2-full final` DEBATE entry or any finding the review itself tagged as a genuine fork with two valid directions: apply it only if `CLAUDE.md` / the codebase points to one correct direction. If it's a real fork with no dominant answer, do NOT guess — leave the code as-is and list it under «Требует решения автора». (Correctness over guessing — same stance as `/plan-fix`.)

## 4. Verify (project's lint + tests)

1. **Discover** the format/lint and test commands in the order of `~/.claude/skills/orchestrate-plan/references/plan-format.md` §Gate-command discovery, the execution wrapper the project documents included.
2. **Format/lint** the changed files with the project's tool.
3. **Run all tests** — issue the project's full-suite command. If `CLAUDE.md` / project memory documents a caveat (a specific runner, a memory-limit flag, known baseline failures, "never run on prod"), respect it: use the documented command and judge the result against the documented baseline, not a naive "0 failures".
4. If a command genuinely can't be determined, say so in the summary and run what you can — don't block.

Fix anything your own changes broke. Do NOT "fix" pre-existing/baseline failures unrelated to the findings — note them instead.

Do not commit; committing is the user's or `/commit`'s. When the author asked to bring the MR to merge, that request covers the commits: after the checks pass, run `/commit` for the code and the tests, then for the documents separately.

## 5. Summary (Russian)

After the last enumerated item closes, print:

- **Готово** — one bullet per finding fixed, grouped by severity (Критические / Важные / Улучшения / Комментарии / Тесты), each pointing at the `file:line` it changed and the one-line fix.
- **Тесты** — tests added/updated (which behaviour they lock). Omit if none.
- **Проверки** — lint + test commands run and their result (against the documented baseline).
- **Документы** — document findings applied on the author's request to bring the MR to merge (§3), each with its `file:line`. Omit if none.
- **Пропущено** — findings deliberately not applied (false positive / contradicts CLAUDE.md), and those of an earlier review that the latest one did not repeat (§0), each with the reason. Omit if none.
- **Требует решения автора** — trade-off / DEBATE forks left for the user, document-fix rows (§3) and the document proposals (§1) that were not applied, as «было → станет» blocks, and the «Для соседнего репо» blocks (§1) as they stand. Omit if none.
- **Старые ошибки вне diff** — one line: how many the report names and their `file:line`, not fixed, not checked by a skeptic, for the author to decide on a debt entry. Omit if none.
