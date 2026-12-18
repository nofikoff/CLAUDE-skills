# <Debt item — the heading an index shows, readable without the body>

- **Context:** <Value>[, <Value>…]
- **Next actor:** <value>
- **Closes when:** <after: specs/NNN-slug | event: <fact> — `<command>` | measure: <what> — `<command>` | decision: <whose>>
- **Affects:** <glob> · <glob>
- **Filed:** YYYY-MM-DD
- **Source:** <link to PR / incident / discussion>

<!-- Next actor: whose turn it is, not who might do the work; the values are the vocabulary in docs/techdebt/README.md.
     Outside "us" and "none", the body says what is expected from that side; with none, the body names the trigger.
     Closes when: exactly one line of one of four kinds — /speckit-revision evaluates it without reading the body:
       after: specs/NNN-slug — closes when that package is dissolved, retired or abandoned; a package only, never an ADR or a date.
         e.g.  after: specs/021-billing-export   (debt taken into the scope of that package)
       event: <observable fact> — `<command>` — closes when the command exits 0.
         e.g.  event: the vendor ships the fixed SDK — `grep -q '"sdk": "4' package.json`
       measure: <what is measured> — `<command>` — closes when the command exits 0; the threshold is written into the command.
         e.g.  measure: deep runs over 20 source files — `test "$(ls docs/_local/deep | wc -l)" -ge 3`
       decision: <whose decision> — not evaluated; the revision shows the name and how long the debt has waited.
         e.g.  decision: product owner
       The command only reads: a command that changes the working tree reads as "not checked". It runs only where
       at most two author addresses committed over 30 days and `git config user.email` is one of them; elsewhere it
       is shown, never run.
     Affects: globs of the code the debt sits in, in the grammar of the ADR `Affects` line (docs-for-agents SKILL.md
       §ADR contract); `none`, alone on the line, for debt bound to no path (a vendor deadline, a measurement of
       search results) — next to a glob it is an error.
     Postponed until: written by /speckit-revision only, never by hand — `- **Postponed until:** YYYY-MM-DD — <reason>`.
     Context: optional — the repo's context vocabulary (the one its ADRs use), separated by `, `.
     A person or a team goes into the body as `Contact: <name or team>`, never as a label. -->

## Context

1–2 lines: what's wrong today, what forced the deferral (out-of-scope MR, dependency on someone else's merge, deferred phase, etc.).

## Action

Sketch — file paths, approach. No full design.

## Definition of Done

- [ ] <verifiable check>
- [ ] <verifiable check>

<!-- Format aligned with docs/techdebt/README.md. On close: `git rm` the file together with every citation of it and every
     `techdebt:` pointer to it in the code, in one commit; audit via `git log docs/techdebt/`.
     When the turn moves to another side: change `Next actor` and write in the body what happened. -->
