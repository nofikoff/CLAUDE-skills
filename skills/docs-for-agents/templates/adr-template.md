# ADR-NNN: <Decision title>

> **Supersedes:** ADR-NNN (partial) — <what of it stops applying>
> **Superseded by:** ADR-NNN

- **Affects:** <glob> · <glob>
- **Related:** specs/<x>.md · ADR-NNN

<!-- Affects: the files whose change can break this decision; no line for a cross-cutting one. Grammar and when it may change after merge: docs-for-agents SKILL.md §ADR contract. -->
<!-- Numbering: NNN from the get-id service (`resolve_project` → `next_id`, type ADR), never from listing `docs/adr/`. Source and fallback: docs-for-agents SKILL.md §ADR contract. -->
<!-- A merged ADR is accepted by definition — there is no status field. Retiring one = a new ADR carrying `Supersedes:`, plus the back line `Superseded by:` added to the one it replaces. One label per line: the contract test parses them that way. `(partial)` marks a replacement of only part of the target and is written on both sides or on neither; a partially superseded ADR stays in force for the rest. Several items are joined with ` · `. Drop both lines when N/A. -->
<!-- Editable in place until the PR that introduces it is merged. After the merge an ADR takes only: a dated `> Correction YYYY-MM-DD: <text>` line (no bold); a canonical rejected line added next to the prose that already justifies that rejection; the `> **Superseded by:**` back line when a new ADR replaces it; the `Affects` line, added or corrected. Prose already there is never rewritten. -->
<!-- A plan or any other author-local file (`docs/_local/`) is named as provenance, never as a markdown link: it resolves for nobody but the author. -->

## Context

2–3 lines: the problem, constraints, what motivates the decision.

## Decision

1 line: what was chosen. Imperative, present tense.

## Consequences

- Positive: …
- Negative / trade-offs: …
- **Rejected: <phrase>.** <Why not — or where the reasoning is.>
- Two alternatives rejected by one argument: <reasoning>.
  - **Rejected: <phrase>.**
  - **Rejected: <phrase>.**
- Follow-ups: ADR-NNN, specs/<x>.md, techdebt/YYYY-MM-DD-<slug>.md

<!-- At least one rejected line per ADR, or it is not an ADR: a description of code goes to a docblock, a procedure to a runbook, a measurement to docs/specs/. The alternative must be one somebody would actually propose — "do nothing" is a strawman. One rejected alternative per line: `- **Rejected: <phrase>.**`, the phrase closed by a period inside the bold, the reasoning after it. The marker is English in every ADR; the phrase and the reasoning take the body's language. A line nested under the one carrying the reasoning may stop at the phrase. Any other bold "Rejected…" / "Отвергнуто…" fails the contract test. Headings — the title included — are English too; the body may be in any language. -->
