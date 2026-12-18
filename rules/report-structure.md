## Report structure (investigations, memos, letters to other teams)

Scope: a **file** carrying more than one question and its answer. Chat is out of scope at any length — a long chat answer uses the summary-paragraph rule in `response-style.md`. Medium is decided by `local-html-deliverables.md`; these slots hold in either.

### Before the rule can fire

**Whole file or not at all.** A file that is only partly report-shaped is out of scope. Never restructure eight sections to serve one.

**Two exemptions, checked first:**

- **A genre whose shape is fixed elsewhere** — ADR, Spec Kit artifacts, techdebt entries, runbooks, release checklists, commit and PR bodies, anything a skill forms. Examples, never a complete list.
- **A text agreed with a party outside this repo.** Its wording changes by negotiation, so re-slotting it unilaterally rewrites someone else's half of an agreement. Genre here is defined by **who masters the subject**, not by whether a template exists — otherwise a whole doc tree with no template reads as "no genre" and gets captured.

**Restructuring a document that already exists: grep for inbound citations first.** A section cited by name or number is load-bearing, and the citing file is often an ADR that is immutable after merge. Breaking those needs its own migration, agreed before the restructure starts — not discovered after.

### Sections

Slot names, not literal headings. A `.md` report takes English headings (`~/.claude/CLAUDE.md` §Documentation); an HTML page for a human takes the language of the page.

**1. Verdict, then frame.** Open with the answer — what was found, what it means, what is being asked. Then purpose and **who has to act**, one line per addressee where there are several; a single "who acts" line across four parties informs nobody.

If the reader has seen an earlier version, one line on what changed.

**2. Questions with verdicts.** Every question this document answers, each with its verdict and no evidence. One line per item, which is the deliberate exception to the item shape in `response-style.md`.

**A table whose first column is the question satisfies this** — do not strip a table with real axes down to bare one-liners, that deletes information and lengthens the page.

**Above roughly eight items the map splits** and each part sits next to its own detail. One flat map of everything is a table of contents, which CLAUDE.md bans and which stops helping long before it stops growing.

**3. Question by question, with evidence.** Same questions, same wording, same order as the map above it.

Each answer states its own standing in prose — once per answer, not per fact — and the four kinds are worth naming because they blur: **agreed** with a counterparty, **requested** of one, **measured** by us, or **not known**. Name the counterparty and the event for the first two, so status cannot be flipped by a one-word edit — a bare `Agreed:` label is the status header the repo bans, and it is exactly the kind nobody remembers to bump when an agreement is withdrawn. For confidence in a fact, `epistemic.md`'s labels apply here as everywhere.

**«Не известно» is written only where the reader's next step turns on the gap, and only after asking the author when the author may know.** On 2026-10-20 a CTO memo said the ClickHouse copy mechanism was unknown; the data engineers run that copy on request, the author knew it, and no decision in the memo depended on it.

A measurement carries **what it was measured against and on what date**, plus how to repeat it — the command, the query, or `file.php:42`. Hours and effort figures carry their scale instead; `effort-estimation.md` governs those.

Rejected alternatives: cite the ADR that holds them, never restate it. No ADR yet → the report records them until one exists.

**4. What is asked, by owner.** Grouped by **who acts next**. Each ask carries three parts, and the third is the one that gets dropped: what is needed, what it unblocks, **what breaks if it is left alone**. Owner grouping never overrides a stated execution order — where steps are ordered, the order is the content.

**5. What has no next actor.** Debt and decisions with nobody to move them. The boundary with §4 is whether a next actor is agreed, not whether a person is named — a role with an agreed hand-off belongs in §4.

**6. Appendices.** Reference tables, links, raw output, long measurements.

### Floor and shape

**§2 and §3 are mandatory once the rule fires.** Everything else is optional, and an empty section is deleted rather than filled. Order holds unless the document argues for its own — a section whose placement is justified in its own text keeps that placement.

### Check, run only when a report was written

1. §2 item count equals §3 subsection count, same order, same wording.
2. Every §3 answer states which of the four kinds it is, with a counterparty where it needs one.
3. Every measurement carries its date; every §4 ask carries its third part.
