---
name: docs-for-agents
description: Bring a repo's CLAUDE.md and docs/ to the agents-first documentation contract — five knowledge classes, adr/specs/techdebt skeleton, CLAUDE.md pointer map, one ADR and techdebt contract across projects — and audit existing .md for class, discoverability, drift against code and duplicates. Use on /docs-for-agents, new-repo docs, «агенты не находят доки» / «не читают доки», «проверить docs на расхождение с кодом», bringing ADRs to one form across repos, or after renaming, merging or deleting a slice — that breaks documents in batches. Does not pick or impose an SDD tool.
---

## Arguments

**Arguments:** "$ARGUMENTS"

- empty → full cycle: inventory → report to disk → show the user → wait for approval → edits.
- `audit` → inventory and report only, not a single edit.
- `init` → repo known to have no documentation: skip the audit, lay down the skeleton, write the CLAUDE.md sections from scratch.
- `affects` → mark the existing ADR corpus with `Affects` lines, batch by batch, each batch approved by the author. Nothing else runs. Procedure: §Marking a corpus with Affects.

## Context

CLAUDE.md:
!`test -f CLAUDE.md && wc -l CLAUDE.md || echo "MISSING"`

Top level of docs/:
!`test -d docs && ls -d docs/*/ docs/*.md 2>/dev/null | head -30 || echo "no docs/"`

Corpus size in git (files / lines):
!`find docs -name '*.md' -not -path 'docs/_*' 2>/dev/null | wc -l; find docs -name '*.md' -not -path 'docs/_*' -exec cat {} + 2>/dev/null | wc -l`

Spec Kit packages:
!`test -d specs && ls -d specs/*/ 2>/dev/null | wc -l || echo "no specs/"`

Already ignored:
!`grep -n 'docs' .gitignore 2>/dev/null || echo "no docs entries in .gitignore"`

---

## Context the files do not carry

AI agents write the code in these repos, and the whole team has them. The reader of every `.md` is
an agent, not a new hire. An agent reads code faster and more completely than a person, so
describing the system is pointless: it will work out structure, algorithms and call graphs more
cheaply than it reads a paragraph about them. Write exactly what the code cannot contain by
construction.

Second: an agent does not search for documentation — it reads what is already in its context.
**A document missing from the CLAUDE.md pointer map does not exist for it**, however correct it is.
The requirement is one, stated once: a line in the map. A mention in some arbitrary CLAUDE.md
paragraph does not replace it — otherwise the check passes and the document stays unreachable.
In a repo with `.claude/rules/` the map is the CLAUDE.md section plus the rule bodies: a line whose
trigger names code lives in the rule whose `paths:` cover that code and loads when such a file is
read or written; the section keeps only triggers with no file to bind them.

Which SDD toolkit drives the work is settled by `~/.claude/CLAUDE.md` §Spec-driven development, not
here, and installing Spec Kit is `/init`'s — the full repo check, which calls this skill for the
documentation part. This skill acknowledges `specs/` when present and leaves a repo's own documented
process text alone — migrating a repo off it is the team's call.

## docs/ skeleton

**Tracked — ships in the MR:**

- `docs/adr/` — one file per decision, `adr-NNN-<slug>.md`. When one is due:
  `~/.claude/CLAUDE.md` §Documentation. Format, numbering and edit boundaries: §ADR contract below,
  common to every project with no local edition.
- `docs/specs/` — long-lived contracts and references: subsystem behaviour, agreements with the
  backend or a neighbouring team, migration rules. Subdirectories are fine (`docs/specs/internals/`).
  Template: `reference-template.md`.
- `docs/techdebt/` — debt the team must know about. **No status field**, for the same reason as in
  ADRs: the file is here, so it is open. Two forms: per-item `YYYY-MM-DD-<slug>.md` (closed by
  `git rm`, history in `git log -- docs/techdebt/`) and a per-context living log
  `YYYY-MM-DD-<context>.md` with `## Open` / `## Closed`, where an item closes by moving within the
  file. Templates: `techdebt-template.md` and `techdebt-README.md`, both common to every project.
  The header of every open entry — a per-item file, an `###` item under `## Open` — carries
  `Closes when` (`after:` / `event:` / `measure:` / `decision:`) and `Affects` (the ADR grammar,
  `none` for debt bound to no path): `/speckit-revision` computes both before every new package, and
  `docs-doctor` section 7 asks for them and reports a line the shared parser
  (`scripts/techdebt_header.py` for `Closes when`, `scripts/adr_affects.py` for `Affects`) cannot
  read. Debt bound to one place in the code gets a one-line pointer
  there, `techdebt: docs/techdebt/<file>.md` in the language's comment syntax, and the commit that
  closes the entry deletes every pointer to it. The debt itself never moves into the comment
  (ADR-055).
- `docs/plans/` — orchestration plans for multi-session work, per `~/.claude/CLAUDE.md`
  §Spec-driven development.
- `specs/NNN-<slug>/` at the repo root — Spec Kit packages (spec, plan, tasks, research, contracts…),
  plus the retirement journal `specs/RETIRED.md`. Their lifecycle belongs to `/speckit-retire`; this
  skill only checks their links and ADR citations and routes what they dissolve into.

**Gitignored — author-local** (`docs/_local/`, add to `.gitignore`):

- `docs/_local/scratch/` — review reports, audits, dumps, throwaway notes.
- `docs/_local/YYYY-MM-DD-<slug>.md` — private notes: access details, local paths, personal
  observations (`~/.claude/CLAUDE.md` §Local project memory). A fact about the project does not
  belong here — it goes into a tracked document.

Nothing agreed lives under `docs/_local/`: a proposal, plan or task breakdown that the change is
built against is a `specs/` package or a `docs/plans/` file, and ships.

Filenames and date prefixes: `~/.claude/CLAUDE.md` §Documentation.

**Templates live next to the skill** — `~/.claude/skills/docs-for-agents/templates/`. If the repo
lacks them, copy: `adr-template.md` → `docs/adr/`, `reference-template.md` → `docs/specs/`,
`techdebt-template.md` → `docs/techdebt/`, `techdebt-README.md` → `docs/techdebt/README.md`. Do not
replace the repo's own templates if it has them.

## Five classes: what has the right to take up space

1. **Rejected alternatives.** Code shows the winning option and never the three rejected ones.
   Unrecorded, they get re-proposed every few sessions. → `docs/adr/`
2. **External agreements.** What a neighbouring system guarantees, what `null` means in a given
   field, which field is temporary, what has already been requested from another team and must not
   be worked around here. → `docs/specs/`
3. **A rule that reads as one option among several.** N places carry one invariant, each with a
   local comment, and nothing says all of them must. Whoever writes place N+1 reads only their own.
4. **Dead zones.** Prototypes, code with no consumers, directories outside the build. Existing code
   is presumed live and maintained by default.
5. **Where agents systematically go wrong here specifically.** A green check that checks nothing; a
   theme token that never darkens; a lock that locks nothing. This class is absent from code by
   definition, and it pays off in the very first session. → a dedicated spec such as
   `docs/specs/agent-traps.md`, opened at the first finding.

**Not written:** anything derivable from code (structure, algorithms, "what this class does", file
lists) and change logs — git holds those. A rejected alternative is not a log: it is a live
constraint addressed to whoever is about to propose it again.

**Written when found, not when the task ends.** The gap is found by whoever is in the code. One line
into an existing home; a new file opens only together with its pointer.

## Discoverability — a hard requirement

CLAUDE.md must have a map section: **what to open when you touch what**. One line per document, and
the line is a trigger ("editing X → open Y, because Z breaks silently there"), not a summary of the
contents.

The map is the mechanism: **a document not in it does not exist.** A new `docs/specs/*.md` is
created together with its map line — or not at all. Write this rule into the section itself.

A separate line for ADRs: before proposing a dependency, a boundary or a subsystem rewrite, look in
`docs/adr/`. List two or three alternatives this project has already rejected on the same line —
otherwise it stays ritual and gets skimmed.

The second legitimate channel is a comment next to code (`// see docs/specs/foo.md`) at the spot
where the invariant gets broken. It complements the map, never replaces it, and rots on its own: see
check 3.

## What to cut from CLAUDE.md

What to cut in general is `~/.claude/CLAUDE.md` §CLAUDE.md & agent-contract docs. Two cases that
section does not name:

- **Rules about a tool the repo does not have.** Check by presence: `.specify/`, `openspec/`, a
  linter config, the directory the instruction names. Absent → the rule misleads.
- **Starter-template leftovers** and dangling lines from experiments (`- test`, `TODO`, a list
  fragment). Nobody sees them by eye because the file is long.

## Work order

1. **Bring the repo's ADR contract to canon.** The ADR contract is common to every project and this
   skill carries it (§ADR contract below). It **outranks** whatever the repo's CLAUDE.md says about
   ADRs: different rules in neighbouring repos mean an agent switching between them applies the
   wrong one, and review catches it as a batch of Criticals. If it diverges, rewrite the CLAUDE.md
   rule to canon rather than bending the pass to the local edition. `adr-template.md` missing → copy it
   from `~/.claude/skills/docs-for-agents/templates/`; present but different → reconcile the two with
   the user, never overwrite: a repo ahead of the canon has grammar its own contract test parses. Show
   the contract edit to the user as its own report line: it changes the repo's constitution. Existing
   ADRs are migrated by the rules in §ADR contract, not rewritten. A repo rule that freezes merged ADRs
   outright does not yet allow the fourth addition (`Affects`); say so in the same report line —
   lifting it takes a local ADR.

   The other CLAUDE.md sections — stack, layers, tests — belong to the repo, and the skill leaves
   them alone. Only the documentation contract is imposed: ADR, directory skeleton, pointer map.
2. **Size the job** (numbers injected above). Up to ~60 documents in git — read each one in full.
   More — triage first: titles, headers, inbound links; read in full only `rewrite` / `delete`
   candidates and everything the map names. If the corpus is huge, tell the user and propose
   splitting the work rather than silently cutting depth.
3. **Run the mechanical checks** (below) — they clear in seconds what takes hours of reading, and
   they set the list of places to look first.
4. **Inventory.** One verdict per file: `keep` / `rewrite` / `merge into X` / `delete` / `pointer`.
5. **Discoverability.** Inbound-link graph: from the CLAUDE.md map, from reachable documents, from
   code comments. A pointer from a gitignored file **does not count** — the team does not have it.
   List everything with zero inbound links separately: dead weight regardless of the text's quality.
6. **Drift.** Check every verifiable claim against the code: paths, symbol names, measured numbers,
   "the code does not have this", "used only here". Re-measure numbers, do not re-copy them.
   Finding format: `file:line → what refutes it`.
7. **Duplicates.** One fact in two homes (spec + techdebt + ADR). Pick the canon, reduce the rest to
   a link.
8. **ADRs separately.** `git log` on each `adr-*.md`: was the text edited after merge instead of a
   `Correction` line or a new ADR? Plus divergence from canon: a `Status` field, a `## Status`
   section, a status header. And decisions an ADR closes off that the code has long done otherwise.
9. **Save the report to `docs/_local/scratch/<YYYY-MM-DD>-docs-audit.md` before the pause.** The
   approval pause is the likeliest place for the session to end; the inventory must survive it on
   disk, or the whole analysis has to be redone.
10. **Show the inventory to the user and wait for approval.** Delete nothing without showing exactly
    what. With `audit`, stop here.
11. **Edit** in this order: spec (drift there affects decisions in code) → ADR → techdebt →
    CLAUDE.md (pointers last, once it is clear what leads where).
12. **Run step 6 on your own additions.** Step 6 checks the old corpus; text written by this same
    pass is checked by nobody, and it is exactly what lands in the next sessions' context as fresh
    and trustworthy. Take your diff and check every claim in the added lines against the code —
    paths, symbol names, "this module does it".
    Separately: **an absolute claim requires checking its negation.** "Unused", "never set
    anywhere", "never", "the only" — grep for exactly what you deny, and add a caveat if something
    turns up. Class 5 above all: a trap written from memory is worse than a missing one — the next
    agent takes it as proof and stops looking.
13. Re-run the checks, append what was done to the report.

## Marking a corpus with Affects

The `affects` mode. An unmarked ADR is invisible to path selection, and nobody marks two hundred of
them by hand — so the script proposes, the author decides, the agent writes.

1. **The repo's ADR contract test first.** Find it (`grep -rl 'Rejected' tests/` or the CLAUDE.md
   map). A parser that does not know `Affects` yet (§ADR contract) → write no line: report the
   change the parser needs and stop.
2. **Candidates.** `python3 ~/.claude/skills/docs-for-agents/scripts/adr_affects.py suggest --limit 10`
   from the repo root: unmarked live ADRs, most-changed paths first, each glob with its `source`
   (`commit` — files of the commit that added the ADR; `adr-text`; `related-spec`) and
   `matches_now`. Drop the ones `docs/_local/adr-affects-backfill.md` already lists as
   `cross-cutting`. Where ADRs carry a `Context` line and CLAUDE.md maps contexts to directories,
   add the context's directories as a broad candidate, source `context`.
3. **Show the batch**: per ADR its title, `decision`, the candidates with source and count, and
   your proposed line — narrowed where `matches_now` says a glob is the whole app. The author
   approves, edits, or marks an ADR cross-cutting.
4. **Write only the approved lines**, through Edit, under the title next to `Related:`. Append every
   ADR of the batch to the journal — `| ADR-NNN | marked | YYYY-MM-DD |` or `cross-cutting` — so
   the next run skips it and the author's consent has a trace.
5. **Run the repo's ADR contract test**, then `docs-doctor.py`: section 9 must show no dead glob
   among the lines just written. Next batch.

## Mechanical checks

```
python3 ~/.claude/skills/docs-for-agents/scripts/docs-doctor.py          # from the repo root
python3 ~/.claude/skills/docs-for-agents/scripts/docs-doctor.py --all    # + weak findings
```

Nine sections; the script's docstring lists them, what is scanned and what each section is
silent on. It finds; it never fixes. Section 9 is `adr_affects.py lint`; how a dead glob is fixed:
§ADR contract, the fourth addition. Two behaviours decide whether a zero can be trusted:

- **Section 2** splits findings into three groups. Strong ones (a path with structure) always
  print; weak ones (a bare filename — likely an example or a file in a neighbouring repo) and
  **declared** ones hide behind `--all`. Declared means a target — a path inside an Action /
  Definition of Done block, or anywhere in `docs/plans/` or `specs/`, whose documents name files
  they are about to create — or the old address on a `> Correction YYYY-MM-DD:` line of the same
  document (legacy `> **History:**` and `> Pointer` forms are read too; with several paths on the
  line, the last is the new address and must exist). The Correction exemption clears
  the conflict between "a merged ADR's text is not touched" and "a path must exist": a frozen
  decision may carry a dead path, and if a `Correction` says where it moved, that is the norm, not
  drift. Without the exemption the check trains agents to rewrite frozen text — exactly what §ADR
  contract forbids.
- **Section 4** finds the map as the CLAUDE.md section with the most links to `docs/specs/**.md` and
  prints its heading — confirm it picked the right one. `@imports` are expanded first, and a path in
  an imported file counts from that file's directory. The check runs **against the map block, not
  the whole file**, and matches whole path tokens: a spec mentioned in some CLAUDE.md paragraph but
  missing from the map is flagged `(mentioned in CLAUDE.md, but outside the map)`. That is the most
  common failure, and a whole-file substring search misses it. With `.claude/rules/` present the
  rule bodies join the map, frontmatter dropped. A directory counts for the files under it when it is
  named as `dir/` or through its `README.md`, never the genre directory right under `docs/specs/`.

Without `python3` the same checks run by hand: grep backticked paths and test each exists; grep
code for `docs/.*\.md` and test the targets; compare `ls docs/specs` against the map block plus
`.claude/rules/`, not the whole CLAUDE.md; check every `npm run …` / `make …` in CLAUDE.md, the files
it `@imports` and `.claude/rules/` against the manifest; collect
`Superseded by:` in `docs/adr/*.md` and grep for citations of those ADRs; grep `Status` in
`docs/adr/*.md` and `docs/techdebt/*.md` — it belongs in neither, in any form.

The machine checks facts only. Document class, duplicates, stale wording and "this is no longer
true although the file exists" are reading, and nothing replaces it.

## Deletion rules

`delete` is the only irreversible verdict, so it has its own procedure. **It applies to sections
exactly as to files.** A `rewrite` pass deletes paragraphs and blocks, whole files only rarely; a
rule written only for files never fires where knowledge actually gets lost. A block being cut goes
through the same four steps as a file:

1. List every fact in it that the code does not hold (external agreements, rejected options,
   measurements).
2. For each, grep `docs/` and code comments for another carrier.
3. If the document is the only carrier, it is **not deleted**: the fact moves to a home from the
   receivers table below, and only then does the file go.
4. Show the user exactly what is being deleted and where the content moved. Delete with `git rm` so
   history stays.

A document that fits none of the five classes but remains the sole carrier of a fact is
`merge into X`, not `delete`.

**Receivers (step 3).** The home is chosen by the question the block answers, not by the file it
lived in or its section title. This table is the canonical routing; `/speckit-retire` routes a
dissolving package by it.

| Block answers | Home |
|---|---|
| "why this and not that" — a decision with its rejected alternative | an ADR: a new one (number from get-id) when the decision is new or changes a merged one's decision — plus `Superseded by:` in the old; a `> Correction` line when it only corrects a fact in a merged ADR. Never a code docblock |
| "what the neighbouring system guarantees, what this field means, what is temporary" | `docs/specs/`, class 2 |
| "all N places must, not just this one" | `docs/specs/`, class 3, plus a pointer comment at each of the N places |
| "the invariant holds exactly at this point in the code" | a comment next to the code, no document |
| "this code is dead" | `docs/techdebt/` if it is due for removal; `docs/specs/`, class 4, if the dead zone is kept on purpose |
| "agents go wrong here systematically" | `docs/specs/agent-traps.md`, class 5 |
| "this is broken and needs work" | `docs/techdebt/` |
| "checked on date X, the run gave Y" — a pass/fail verification | the commit message — of the commit that removes the document, or of the change the check verified |
| "how much there was" — a size, a count, a share that later work is judged against | `docs/specs/` next to the subject it measures, with the measurement date in the sentence; dropped only when a command re-measures it |

Why the table is shaped this way:

- **A comment at the code receives only a local invariant.** A rejected alternative does not move
  into a comment or docblock: the comment leaves with the code it explains, and nobody greps
  comments before re-proposing a dependency. Class 1 lives in an ADR or nowhere.
- **A new ADR assembled from a split document is a new document, not a move.** Context describes the
  circumstances of that decision, not today's code; where today's code has moved on, say so in a
  dated line instead of rewriting the Context retroactively.
- **A new spec is created together with its map line.** A fact moved into `docs/specs/` without a
  pointer is lost just as surely as a deleted one — see §Discoverability.

**What gets cut by mistake most often** — three kinds of block that look alike:

| Block answers | Example | Fate |
|---|---|---|
| "what was done and how it was checked" | "Verified at pre-flight", a migration report, a linter run | log → moves out (see the receivers table) |
| "why not that way" | a list of considered options with scores, "rejected because" | **class 1, stays forever** |
| "how much there was" | a size measurement, an error count, a traffic share | stays, with its date — the receivers table names the home |

The second and third are routinely mistaken for the first, because all three look like a list with
numbers. Tell them apart by the question, not the shape.

## ADR contract (common to every project)

One edition for every repo. There are no local variants: an agent moves between projects and applies
the rule from one in the next. A divergence is fixed by bringing the repo to this section (step 1 of
§Work order), not by an exception in the pass.

**No status.** A merged ADR is accepted by definition — no `Status` field in the header, and the
words `Proposed` / `Accepted` do not appear. Revoking a decision is a new ADR with `Supersedes:`,
plus a `Superseded by:` line in the old one. Both live in one blockquote under the title, **one
label per line** — the contract test parses a line as one label — and are dropped when not
applicable. `(partial)` marks replacing only part of the target, on both sides or on neither; a
partially superseded ADR stays in force for the rest:

```markdown
# ADR-NNN: <Decision title>

> **Supersedes:** ADR-NNN (partial) — <what of it stops applying>
> **Superseded by:** ADR-NNN

- **Affects:** app/Domain/Identity/** · bootstrap/app.php
- **Related:** specs/<x>.md · ADR-NNN
```

A status header (`> **Status:** … · **Updated:** …`) is exactly the line people forget to update,
and then it lies with more confidence than silence would. The code a document cites answers for its
currency.

**`Affects` names the files whose change can break the decision** — not where it is implemented: a
scrub-before-auth decision lives in a middleware and breaks in `bootstrap/app.php`. Optional, one
line in the label list, outside the blockquote. Globs from the repo root joined by ` · `: `**` spans
any depth including none, `*` stays inside one segment, `?` and `[…]` are wildcards too — a directory
literally named `[id]` is written `?id?` — case counts; no leading `/`, no `..`, no negation. A cross-cutting decision (numbering, naming, process) carries no line — path selection would
put it on every diff — and so does one not marked yet; nothing tells the two apart, and neither
takes part in path selection. `scripts/adr_affects.py match <paths>` returns the live ADRs whose
globs cover the paths, ranked by the most specific glob; `/review2`, `/speckit-plan`,
`/speckit-analyze` and `brainstorming` call it, and `/docs-for-agents affects` marks an existing
corpus.

**Every ADR closes off an alternative, by name.** At least one line in the canonical form:

```markdown
- **Rejected: <phrase>.** <reasoning>
  - **Rejected: <phrase>.**        # nested under a line that carries the reasoning
```

The rejected alternative is what an agent opens an ADR for — it is the live constraint on whoever is
about to propose it again (class 1). Nothing rejected → not an ADR: a description of code is a
docblock, a manual procedure a runbook, a measurement or contract `docs/specs/`. The test of a real
alternative is negation: somebody would actually propose it. "Do nothing" is a strawman and passes
no review. A fully superseded ADR is exempt — its rejections no longer hold.

**Headings and markers are English in every ADR** — the title, `## Context`, `**Rejected:**`,
`Positive:` — whatever the body's language. Markers are parsed and headings are found by name; two
spellings of one marker (`Rejected` / `Отвергнуто`) is exactly the drift a contract test exists to
stop. The phrase and the reasoning after the marker stay in the body's language.

**Enforced by a test in the repo, not by review.** The reference implementation is work-backend
(its checkout is named in the private part): `tests/Support/Adr/AdrFileParser.php` parses the header, the
`Rejected` lines and the headings, and reports every violation of a file in one run;
`tests/Feature/Architecture/AdrClosesOffAnAlternativeTest.php` requires a `Rejected` line from every
ADR not fully superseded. Port the idea, not the PHP — the parser is small in any language. The
parser also owns `Affects`: its grammar above, and every glob matching at least one tracked file. A
parser that rejects unknown labels — work-backend's does — learns `Affects` before the first line
is written, or that line fails the suite. On an
existing corpus the test carries a **shrink-only exemption list**: the ADRs merged before the rule,
frozen by number, and a second assertion fails when a listed ADR gains its line or disappears, so
the list empties itself as the corpus is fixed and nobody can add a new ADR to it.

**The immutability boundary is the merge, not the word "accepted".** Until the PR introducing the
ADR is merged, the text is edited freely in its branch. After the merge only four things are added
to the file:

1. `Superseded by: ADR-NNN` in the header;
2. a dated `> Correction YYYY-MM-DD: …` line — it records **everything** that changed since the
   merge: a moved file, a vanished symbol, "the helper has since been removed", a refined fact. The
   line is added; the Context / Decision / Consequences text is not touched;
3. a `Rejected` line placed next to prose that already argues that rejection — it names what the
   text already says, so it is metadata, not a revision. An alternative the text only implies is
   the author's to write, not an agent's;
4. the `Affects` line — added, or corrected when code moves. It says where the decision can be
   broken, not what was decided, so a dead glob is fixed by editing the line itself, never by a
   `Correction`. An agent writes it only on the author's explicit consent in the session.

The boundary binds agents. The human author may edit a merged ADR surgically on their own
responsibility — a dead link, a stale claim, a mistranslated title — and then the test suite is the
check, not this rule.

This settles the perennial argument: an ADR pointing at a nonexistent file is fixed not by editing
the path in frozen text but by a `Correction` line saying where the path moved. Frozen text with a
dead path is normal when such a line stands next to it; without one, the document is broken. The
mechanical check knows this exemption (section 2 above).

A substantive revision is a new ADR only. Editing Decision retroactively erases what the ADR existed
for: the next reader never learns the decision changed.

**Numbering comes from the get-id service** (MCP `get-id`, user scope): `resolve_project` with
`git remote get-url origin`, then `next_id` with `type: ADR` and the slug. It is the only source that
a colleague's machine and a parallel branch see too — every local source orders one user's sessions
at best. Not `ls docs/adr | tail`: it sees only the current branch.

Refusals. No `get-id` tools, `type_not_enabled`, a retired project or `project_private` → stop and
pass the refusal on to the user; a private project is never registered. `project_not_registered` →
propose `register_project` and run it on the user's yes, as `/init` step 4 does. The fallback below
exists only on their explicit word **for that repo**, never as an automatic retreat:

- Author-local counter: `docs/_local/adr-numbering-counter.md` of the main worktree —
  `"$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")/docs/_local/"`, after
  `git check-ignore` confirms the path is ignored — so every worktree shares one counter. Its `Next
  free ADR` line holds the number; after taking a number, bump it by one. Missing → seed it with the
  highest ADR number on any branch plus one: `git log --all --name-only --format= -- docs/adr`. A
  counter left in the older home, `~/.claude/projects/<path-encoded main worktree>/memory/`, is
  moved here on first use.

**Sections:** the shape `~/.claude/CLAUDE.md` §Documentation Style fixes — Context → Decision →
Consequences as bullets. A "what was checked before merge" section does not live in an ADR — see
§Deletion rules.

**Migrating an existing corpus** follows these same rules, not a rewrite. An ADR with an old
`## Status` or a status header: drop the field, and if its content carries a fact ("Revised
2026-05-15: …"), turn it into a `> Correction 2026-05-15: …` line. That is adding and removing
metadata, not a revision — Context / Decision / Consequences stay as they were.

**ADRs without a `Rejected` line are sorted, never bulk-deleted.** Missing the canonical line almost
never means missing a decision — work-backend, 2026-10-01: 58 of 144 ADRs had none, and 55 already
argued their rejection in prose. Read each one in full (parallel readers for a large corpus, each
quote checked against the file) and put it in one of three groups:

1. **The prose already argues a rejection** → add `Rejected` lines next to that prose, with a
   one-sentence reason condensed from it — no new facts.
2. **A real decision, the alternative only implied** by the title or Decision → the author writes
   the line or leaves the ADR on the exemption list.
3. **No choice was made** — a procedure, a description of code, somebody else's decision recorded
   here → dissolve by genre (§Deletion rules receivers), re-point every citation, delete the file.
   Check first whether it is the only home of a decision a neighbour cites: in that run the
   "superseded" predecessor turned out to be the real decision, wrongly marked fully superseded.

The sort surfaces the rest as a by-product — partial supersessions written as full, a still-valid
rejection living only in a fully superseded ADR, dead links — so record those as it goes.

## Constraints that save time

- **Rename techdebt when the subject changes, not when the wording gets sharper.** The slug became
  inaccurate but the debt is about the same thing → leave the name, fix the content, and if needed
  add "filed against X, which became Y". The debt **narrowed to a different subject** (the file is
  `mark-prototype-slices`, the text has long been about credentials in seed JSON) → `git mv` to the
  new name, with the reason in the commit message. `git mv` keeps history, so "date and slug are the
  identity" does not hold here; a file nobody finds by its own topic fails its only job. Keep the
  date prefix: it says when the debt was filed, not when it was rewritten.
- **A narrowed debt is edited as a whole.** Context, Action and Definition of Done are one block.
  Some items closed → rebuild all three, not just the one that caught the eye. Typical failure:
  Context says "the banner is already covered", DoD accounts for it, and Action still demands a
  spec for the banner — and someone writes it.
- **Move Journal sections out of ADRs into a named home, never delete them**: migration reports,
  test-run measurements, linter warning lists, "what was checked before merge". The home comes from
  the receivers table in §Deletion rules. **No home → the block stays where it is.** "Move out"
  without an address reads as "delete", and then class 1 washes out of the ADR: a list of considered
  options looks exactly like a run report and leaves with it. The second table of that section tells
  them apart.
- **A measured number lives with its date.** "~1900 lines" without a date reads as current a month
  later.
- **A superseded document is not "fixed" to match today's code** — its Context describes the past.
- **Do not change the body language of documents.** A mixed corpus (some Russian, some English) is
  normal; translating for uniformity is work with no result and a risk of losing meaning. File and
  directory names, headings and label markers must be English — they are navigation, not body
  (§ADR contract); a non-ADR document gets its headings translated when it is next touched.
- **Do not invent on behalf of an absent owner.** If the file list in someone else's debt is stale,
  mark it as not re-verified rather than making up a new one.
- **Run after every major rename.** Moving or merging a slice breaks documents in batches: one
  `reports` → `analytics` took down four documents at once in a real run.

## init mode

A repo without documentation. Do not write specs in advance — there is nothing to fill them with but
a retelling of the code. The minimum laid down at once:

1. Skeleton `docs/{adr,specs,techdebt}/` with templates + `docs/_local/` in `.gitignore`.
   `adr-template.md` goes in from `templates/` as is — it is common to every project and not edited
   locally.
2. CLAUDE.md: stack and the commands that act as gates (check against the manifest!), architectural
   boundaries not derivable from `ls`, a section on the five classes and the layout, the ADR contract
   in this skill's edition, an empty map with the rule "a new spec is created together with its line
   here". Check `resolve_project` for the repo: not registered → propose `register_project` and run
   it on the user's yes (§ADR contract, numbering).
3. `docs/specs/agent-traps.md` is not created now but at the first finding — together with its map
   line.

Style for everything written: `~/.claude/CLAUDE.md` §CLAUDE.md & agent-contract docs and
§Documentation Style.

## Acceptance

Beyond what §Work order already requires:

- [ ] CLAUDE.md carries the five classes, the ban on code-derivable content and logs, the tracked /
      author-local split, the "what to open when you touch what" map and the `docs/adr/` line;
      `docs/{adr,specs,techdebt}/` exist with templates and `docs/_local/` is in `.gitignore`.
- [ ] `docs-doctor` prints zeros in all nine sections, or the report explains each exception (for
      example, a path into a neighbouring repo, or section 9 `skipped` below Python 3.13). Section 4
      printed the map heading, and it is the right map.
- [ ] Every map entry is a trigger line, not a summary of the document.
- [ ] The ADR contract in CLAUDE.md matches §ADR contract, and the repo's `adr-template.md` is the
      one in `templates/`, or the report lists what the repo's own edition adds to it. Revocation is a
      `Supersedes:` / `Superseded by:` pair, never a status.
- [ ] No merged ADR was edited in its body: a corrected fact is a `> Correction` line, a changed
      decision is a new ADR.
- [ ] Every ADR not fully superseded carries a `- **Rejected: <phrase>.**` line, and ADR headings
      and markers are English — enforced by a contract test in the repo, or the report names the
      test as missing and lists the ADRs still without the line.
- [ ] Each new ADR's number came from get-id (or, where the user allowed it for this repo, from the
      counter, bumped).
- [ ] No fact lives in two documents.
