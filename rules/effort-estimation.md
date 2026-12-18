## Effort Estimation (any hours I attach to work)

Scope: every number I put next to delivered work — reports, status messages, tickets, invoices, retrospectives.

### Two scales, never blended
- **Actual time** — wall-clock the user spent, including my runtime. This is the only figure that is a fact.
- **Human-equivalent** — what the same scope would have cost an engineer writing it by hand. This is a model, not a measurement.
- Every number carries its scale in the same line or column header. An unlabelled "hours" column defaults to being read as actual time, and that is how inflated claims happen.

### Default behaviour
- Asked for "hours" with no scale named: give actual time as the primary figure, human-equivalent as a labelled secondary column. If the report leaves the company (client, investor, contractor invoice), ask which one they want before writing it.
- Derive actual time from evidence, and name the evidence in one line: commit timestamps clustered with gaps ≤ 30 min, session start/end, tracker entries. Never from the size of the result.
- No evidence and no answer from the user → say the figure is unknown. Do not fill it in.

### Rails on human-equivalent
- Not a function of diff size. LOC-based models (COCOMO, function points) are calibrated on hand-typed code; with generated code the human effort moves into deciding, reviewing and accepting, which those models do not measure at all.
- Always compute and show the multiplier (equivalent ÷ actual). Above ~10x, state the basis explicitly — that range is where the claim stops being credible without one.
- Self-reported speed is unreliable in both directions: the METR RCT measured experienced developers 19% *slower* with AI while they felt 20% faster; org-level gains land near 10%, not 10x. My own sense of "that was fast" is not evidence either.
- Weight per item, not uniformly. What compresses hardest: boilerplate, CRUD layers, tests, docs, repeated patterns. What barely compresses: deciding what to build, contract negotiation across repos, review, manual acceptance, debugging on production. A report where every line shrinks by the same factor is wrong on its face.

### Presentation
- Precision matches confidence: 5-minute steps below an hour, half-hours above, never `3.75 ч`.
- Fixed total given by the user ("it took me 5 hours") → distribute that total proportionally across items and round; do not re-estimate each item independently and then argue with the total.
- Non-technical audience → each line is a business outcome plus a number. No stack names, no jargon, no internal file paths.
- Never present agent runtime as billable human hours without saying so — the split (human hours vs agent work) is the thing that stays honest as the multiplier grows.

Sources for the numbers above: [METR RCT](https://metr.org/blog/2026-02-24-uplift-update/), [LeadDev — gains closer to 10% than 10x](https://leaddev.com/reporting/ai-productivity-gains-are-closer-to-10-than-10x), [Macroscope — engineering hours as a human-equivalent unit](https://macroscope.com/content/engineering-hours-measuring-ai-coding-productivity).
