---
name: speckit-revision
description: "Revision of what a repo leaves unfinished, run before every new Spec Kit package: finished packages not dissolved yet, tech debt whose `Closes when` is met, debt in the new feature's area, our own debt filed over a month ago and still open, code pointers to a deleted debt entry. Use when /speckit-specify reaches its revision step, when the user runs /speckit-revision [NNN], asks «что недоделано», «ревизия перед новой спекой», what to close or dissolve before starting a feature, or when /speckit-gates reports `gate:revision status:MISSING`."
allowed-tools: Bash, Read, Edit
---

# Speckit-Revision Skill

**Arguments:** `"$ARGUMENTS"` — empty, or a package `NNN` / `NNN-slug`.

The rows come from one script; the skill never re-derives them in prose:

```
python3 ~/.claude/skills/speckit-revision/scripts/revision.py scan [--repo DIR] [--area GLOB...] [--today YYYY-MM-DD] [--json] [--no-checks]
```

Exit `0` rows collected (the empty list included), `2` usage error or unreadable input, `3` not a
git repository. Without `--json` it prints the table for the author — `| # | Что | Почему | Факт |`,
rows grouped by reason, a cell cut to fit the terminal given in full under the table, then what is
hidden until a date and what was not checked. A bare `.md` name in «Что» is `docs/techdebt/<name>`.
`event:` and `measure:` commands of debt entries run inside the scan (up to 5 minutes), so they run
once per revision: every later scan of the same revision takes `--no-checks`, which runs none and
gives those entries `check-not-run` «проверка пропущена на повторном проходе».

## Modes

| Invocation | Phases | What is written |
|---|---|---|
| step 0b and 7b of `/speckit-specify` | decide, then apply after the number | everything §Apply lists, into the new package |
| `/speckit-revision NNN` | decide, apply | `Postponed until`, `/speckit-retire`, and the `- Revision` line into package NNN — this closes its `gate:revision MISSING` |
| `/speckit-revision` | decide, apply | `Postponed until` and `/speckit-retire` only; the outcome goes into the answer, no `- Revision` line |

Both standalone modes offer `close`, `dissolve` and `postpone`, not `scope`: there is no new
package to take a debt into.

## Decide — before the package number

Nothing is written in this phase. The author dropping the feature here costs no number, and an
interrupted revision leaves the tree as it was; the next one shows the same rows.

1. **Area.** From the agreed feature description propose the globs the feature will touch, in the
   `Affects` grammar (`~/.claude/skills/docs-for-agents/SKILL.md` §ADR contract): a directory as
   `dir/**`, a named file as itself. The description names no path → propose none and say so.
2. **Scan** with those globs as `--area`, from the repo root.
3. **Show** the script's output verbatim, the proposed area above it, and ask for one answer that
   confirms or corrects the area and decides every row. The author corrects the area → scan again
   with the corrected globs and `--no-checks`, keep the `event:`/`measure:` results of the first
   scan for those entries, and ask only about the rows that appeared or went away.
4. **Decisions**, one per row:

   | Decision | Allowed on | Meaning |
   |---|---|---|
   | `close` | debt, pointer | the author closes the entry (or deletes the pointer) separately; the revision only records it |
   | `dissolve` | package | `/speckit-retire NNN` now, under §Apply's dirty-tree rule |
   | `scope` | debt, pointer | taken into the new package: a debt's `Closes when` becomes `after:` that package; a pointer is fixed by its work |
   | `postpone` | package, debt | hidden until a date, default today + 14 days, with a reason |

   A pointer takes no postponement: one edit fixes it. A table longer than 15 rows may be decided
   one decision per reason group; the record still names every row. No area confirmed → no
   `affects-overlap` rows, and the record says so.

## Apply — after the number and the written spec.md

Only these edits, and only as the author decided:

1. **Scope** → in the debt's header, `- **Closes when:** after: specs/NNN-slug` with the number just
   issued, replacing the old `Closes when` line; for a living-log item, among the lines under its
   `###` heading.
2. **Postpone** → `- **Postponed until:** YYYY-MM-DD — <reason>` in the debt's header (or under the
   log item's `###`); for a package, `**Postponed until**: YYYY-MM-DD — <reason>` under `**Status**`
   in its `spec.md`. An existing line is replaced, not doubled.
3. **Dissolve** → first `git status --porcelain`. It shows anything besides the new package's
   directory and the files steps 1–2 edited → do not call `/speckit-retire`; the record says
   `dissolve → отказ: грязное дерево (<files>)`. Otherwise run `/speckit-retire NNN`: inside its
   steps `skills/speckit-retire/scripts/gates.sh` runs with `SPECKIT_ALLOW_DIRTY=1` in the
   environment, and its dissolve commit stages only the paths it moved (the rule `gates.sh` prints
   with `clean-tree SKIP`) — without the variable `clean-tree` fails on every call, since this phase
   always leaves the tree dirty. `/speckit-retire` refusing is recorded the same way, with its
   reason, and the new package is still created.
4. **Record** → one line in `## Clarifications` of the package's `spec.md`; no such section → create
   `## Clarifications` right before `## User Scenarios & Testing`, where `/speckit-clarify` will look
   for it:

   ```markdown
   - Revision 2026-11-20: specs/012-x → dissolve; docs/techdebt/2026-09-19-a.md → scope; docs/techdebt/2026-10-12-b.md → postpone до 2026-12-04 (ждём замер); область: skills/seo/**
   - Revision 2026-11-20: нечего закрывать
   ```

   Every row with its decision or its refusal; the confirmed area, or `область не подтверждена —
   строк пересечения нет`; a `Не проверялось` reason that removed a class of rows (Affects not
   compared, no journal). A package without this line is not created.

`close` changes nothing on the object: deleting a debt entry, with every `techdebt:` pointer to it,
is the author's separate action. The revision never deletes, moves or dissolves on its own.
