# Tech-debt registry

Debt the team must know about. Private, pre-promotion notes live in `docs/_local/` (gitignored).

**No status field.** The file is here — it is open; closed — it is deleted. A status that has to be
maintained separately drifts from reality within the first week, and the directory stops being an
honest snapshot of what is open now.

Two forms, both legitimate:

- **Per-item:** `YYYY-MM-DD-<slug>.md` from `techdebt-template.md`. Closed by `git rm` together with
  every citation of it — audit via `git log docs/techdebt/`.
- **Per-context living log:** `YYYY-MM-DD-<context>.md` with `## Open` / `## Closed` sections, new
  items on top, each open `###` carrying its own `Next actor`, `Closes when` and `Affects`. An item
  closes by **moving to `## Closed`** within the same file; a log with nothing left open is
  `git rm`-ed like a per-item entry.

An entry whose paths no longer exist is worse than none: it sends the next agent to a file that is
not there. A slice renamed or split — fix the paths in the entry. The filename is not changed for
the sake of sharper wording; a rename is justified only when the subject of the debt itself changes,
and then it is `git mv`, so history stays.

## Next actor

Whose turn it is — not whether anyone has planned the work. One value per entry, from this list:

<!-- One row per side this repo waits on. Keep `none`: it waits for an event, not for a decision.
| Value | The next step belongs to |
|---|---|
| `<us>` | this team, planned or not |
| `<other team>` | <who> — the body says what is expected from them |
| `business` | a person's decision: the product owner or management |
| `none` | nobody, until the trigger the body names happens |
-->

When the turn moves — the other side answered, did its half — change `Next actor` in the same change
that writes into the body what happened.

## Closes when

One line per entry, of one of four kinds. `/speckit-revision` evaluates it before every new Spec Kit
package, so an entry whose condition has come up is offered for closing without anyone re-reading
the body:

| Kind | Closes when |
|---|---|
| `after: specs/NNN-slug` | that package is dissolved, retired or abandoned — debt taken into a feature's scope |
| ``event: <fact> — `<command>` `` | the command exits 0: a token rotated, a dependency released |
| ``measure: <what> — `<command>` `` | the command exits 0; the threshold is written into the command |
| `decision: <whose>` | never computed: the revision shows whose decision and how long it has waited |

The command only reads. One that changes the working tree reads as "not checked" and is not rolled
back. The command runs only in your own repo: over the last 30 days at most two author addresses
committed (case-insensitive) and `git config user.email` is one of them. Anywhere else — no commits in
30 days, a clone of someone else's repo, an empty `user.email` — it is shown, not run.

## Pointers in the code

Debt bound to one place in the code carries a one-line comment there naming its entry —
`techdebt: docs/techdebt/<file>.md`, in the comment syntax of the language. Closing the entry
deletes every pointer to it in the same commit; a pointer left behind is reported by the revision as
dangling.

<!-- A repo that generates an index from the entries (grouped by context and Next actor) drops the two
     lists below and points at the index instead: a hand-kept list beside a generated one drifts. -->

## Per-item

<!-- - [<debt title>](YYYY-MM-DD-<slug>.md) -->

## Per-context logs

<!-- - [<context> — <what the log is about>](YYYY-MM-DD-<context>.md) -->
