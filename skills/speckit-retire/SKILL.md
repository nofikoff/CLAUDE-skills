---
name: speckit-retire
description: "Take a Spec Kit package (specs/NNN-<slug>) to the end of its life: dissolve its content into the repo's living docs, then remove the directory from the tree. Use when the user runs /speckit-retire NNN, asks to close or remove a merged package, closes a release that has packages ready for removal, asks why merged packages pile up in specs/, wants the content of a removed package back (--restore), or asks what a repo has to define for package retirement (a new repo's baseline is /init)."
allowed-tools: Bash, Read, Edit, Write, Glob, Grep
---

# Speckit-Retire Skill

**Arguments:** `PKG [--dissolve|--remove] [--abandoned] [--release TAG] [--release-dir DIR] [--dry-run]`, or `--restore PKG`. `PKG` is `NNN` or `NNN-slug`.

**The package key is `NNN-slug` when a number is shared** (legacy repos have two directories under one number). Journal state, gates and restore are per (Num, Slug) pair; a bare `NNN` that names two packages — in the tree and the journal together — exits 2 with the candidates, and the answer is `NNN-slug`.

A `specs/NNN-*` package is one feature's workbench, not an archive. Its knowledge moves by genre
into documentation that already exists and is already maintained; the directory is removed; git
and the journal remain the archive. The rationale lives in an ADR of the repo where the skill runs,
where it has one; where the genre table comes from — §What is read from the repo.

## Two phases, and why there are two

| Phase | When | What it does | Journal event |
|---|---|---|---|
| Dissolve | the feature is merged into the integration branch | content moved by genre, references re-pointed | `dissolved` |
| Remove | the release closes | `git rm -r` of the directory, residue into the commit body | `retired` |

Days pass between them: meanwhile the release checklist and runbook read the packages'
`quickstart.md` and write results into their `checklists/`. Removing the directory at merge pulls
the floor out from under a procedure a human has not finished yet.

Exceptions: a package whose work **will not be done** goes `--abandoned` (one event, no dissolve).
A package whose work is done but **does not ship through a production release** (docs, tooling,
rules) goes through both phases in one commit — two events in a row.

## What to run

```
~/.claude/skills/speckit-retire/scripts/ledger.sh  numbers|keys|states|state PKG|slug PKG|sha PKG|validate
~/.claude/skills/speckit-retire/scripts/ledger.sh  append NNN <slug> <event> <sha|-> <release|-> <mr|-> [note]
~/.claude/skills/speckit-retire/scripts/gates.sh   dissolve|remove|abandoned PKG [--branch B] [--release TAG] [--release-dir DIR] [--only in-branch]
~/.claude/skills/speckit-retire/scripts/inventory.sh PKG
~/.claude/skills/speckit-retire/scripts/restore.sh PKG [--out DIR]
~/.claude/skills/speckit-use/scripts/pin.sh        show|clear     # remove step 7; owned by /speckit-use
```

The scripts print their own results — quote their output, do not paraphrase it. Exit codes: `0`
success, `1` gate failed, `2` usage error, `3` environment or corrupted journal.

## Procedure

**The default phase comes from the journal**: package absent → dissolve; last event `dissolved` →
remove; `retired` → refuse and point at `--restore`. `--dissolve` / `--remove` override that when
the journal and the tree disagree. Last event `reopened` → dissolve again: the second cycle of the
same package.

### Dissolve (`--dissolve`)

1. `gates.sh dissolve PKG`. Failed — stop and quote the reason.
2. `inventory.sh PKG` — content per artifact and outside references with a preliminary
   "contract / provenance" label.
2a. **Success Criteria verdicts.** Every `SC-NNN` under `## Success Criteria` of `spec.md` gets
   one verdict, checked now and not copied from the package's own claims:
   - `met` — evidence named in the cell: the command, query or test that shows it, and the date it
     was run. Run it where it can be run from here; a green suite proves an SC only when a test
     asserts that SC's number;
   - `unmeasured` — nobody can tell yet, and why (needs production traffic, needs a user);
   - `not met` — measured, and the outcome misses the criterion.
   It is the only point in the pipeline where what the spec promised meets what was built, and
   without it a package dissolves with its promises unchecked. Shown as its own table next to the
   step 3 layout and approved with it. `not met` is open work (step 4 bullet) unless the author
   accepts the miss — then the acceptance and its reason go into the commit body. `unmeasured` is
   residue (step 5). The step 6 ledger note carries every verdict that occurred, an accepted miss with its
   reason: `SC 2/4 met, 1 unmeasured, 1 not met (accepted: <reason>)`; a spec with no
   `## Success Criteria` section → `SC: none in spec`.
3. Read the repo's genre table (see "What is read from the repo") and **propose the layout to the
   author as a table**: item → destination → the table row the decision rests on — cells of a
   few words, reasoning in numbered notes under it (`~/.claude/rules/response-style.md`, the
   table-width bullet of §Length and shape). Two rules remove
   the arbitrariness: **no genre found means residue** (into the commit body, not an invented
   home), and **a reference is contractual if it is how someone learns a fact the code or another
   team needs**, otherwise provenance.
4. Wait for approval. **Move nothing before it.** Then move each block to the home the repo's
   genre table names; where the repo has none, by the canonical routing — the **Receivers table**
   in `~/.claude/skills/docs-for-agents/SKILL.md` (§Deletion rules → "Receivers (step 3)"), not
   restated here. Measurements split in two there, and the split is what gets lost: a "checked
   on date X, the run gave Y" log goes to the commit message, a "how much there was" number to
   `docs/specs/` with its date. Retire adds only what that table has no row for:
   - unfinished production rollout steps → the release checklist (**not** techdebt);
   - open work → an entry from the repo's techdebt template, with every label it requires
     (`Next actor` and `Context` included where the template has them), and the repo's index
     rebuilt in the same commit when it generates one — a free-form note fails its format check;
   - re-point contractual references to the new address; rewrite provenance as text without a
     link: `agreed in NNN, retired <sha>`.
5. Collect the residue (a clarification "between two equal options", an unmeasured SC, narrative)
   into a draft commit body.
6. `ledger.sh append NNN <slug> dissolved - - <mr> "<SC count from 2a>[; note]"` and commit with the trailer the `in-branch`
   line of step 1 names (`Spec: NNN-slug` on a shared number; the rule's home is the `in-branch`
   gate of `scripts/gates.sh`).

### Remove (`--remove [--release TAG]`)

1. `gates.sh remove PKG` — this also checks that the last event was `dissolved`. References from
   other packages whose last event is `dissolved` do not fail the reference gate: they leave the
   tree at a release close too. References from live packages do.
2. Release checks from `quickstart.md` and open `checklists/` items → the runbook in the release
   folder. No runbook — create it: those items have nowhere else to go.
3. `git rm -r specs/NNN-<slug>`.
4. `ledger.sh append NNN <slug> retired $(git rev-parse HEAD) <TAG|-> <mr>` — the sha is taken
   **before** the commit; that is the state where the package is still whole.
5. Commit: the body carries the residue, the last line is the trailer the `in-branch` line of
   step 1 names — the same rule as dissolve step 6.
6. Offer `git tag spec/NNN-<slug> <sha>` on confirmation. A refusal or a protected-tags policy does
   not undo the retire — the sha is already in the journal. Pushing the commit and the tag is the
   author's call: name it, never run it (`~/.claude/rules/response-style.md` §Closing a finished
   piece of implementation).
7. Pointers. `pin.sh show`; only if it names `specs/NNN-<slug>`, run `pin.sh clear` — a batch
   retire runs from a session pinned to a different package, and that pin stays. If the shared
   `.specify/feature.json` names the removed package, delete it with
   `SPECKIT_RETIRE=1 rm .specify/feature.json`: the prefix lets the hook pass it from a session
   pinned to another live package, and a deletion is the one change Edit/Write cannot make, so it
   is no Bash write in their place (`~/.claude/rules/tool-discipline.md`). Never clear the file by
   a redirect.

### `--abandoned`

The integration-branch gate and the `dissolved` requirement do not apply. The event must carry a
reason and, if there is one, the replacement. Everything else is as in remove, including **the sha
before `git rm`**: abandoned removes the directory like `retired`, and without a sha `--restore`
would depend on a tag retire does not create.

### `--dry-run`

Runs every gate **without stopping at the first failure** (the whole work list is needed) and
prints six blocks: each gate's result · the inventory · the layout table · the reference list with
classification · draft commit body and journal row · the commands that would run. No file is
created or changed.

### `--restore PKG`

`restore.sh` extracts the content into a temporary directory **outside the repo** and prints the
path. It is addressed by `PKG`: the sha comes from the journal. Extracting into `specs/` is impossible by construction — otherwise restore would be a
second resurrection path, past the gates and the journal. Last event `dissolved` → the directory is
still in the tree, and the script says so. A directory under the old name after `retired` /
`abandoned` is not the package (typically an empty shell recreated by `setup-plan.sh`) — the script
warns and extracts from the journal anyway. Sha unreachable (history rewritten) → the tag
`spec/NNN-<slug>` is tried; no tag either → the content is lost, and the script says so plainly.

The restored directory is a working copy for a new package. Facts already moved stay at their new
addresses; a repeat dissolve does not duplicate them.

Bringing the package back **under its old number** is the author's call and a separate act:
`git checkout <sha> -- specs/NNN-<slug>` in the tree — the sha itself, not its parent: it is
already the last state with the package whole (step 4 of remove), and on a merge commit `^` would
follow only the first parent — then `ledger.sh append NNN <slug> reopened
<sha> - -` in the same commit, plus whatever the repo's journal preamble demands on that commit
(a trailer its CI guard reads, for one).

## What is read from the repo, what defaults

The skill is portable: nothing in it is repo-specific except what it reads in place.

| What | From | Default if not found |
|---|---|---|
| Genre table (where things move) | `CLAUDE.md`, then `docs/CLAUDE.md`: a markdown table whose header row has a `Genre` / `Жанр` column, or the `\| Block answers \| Home \|` table `/docs-for-agents` writes. A row of it naming `specs/NNN` that hands routing to another document (a link, or `ADR-NNN`) is followed: that document's table is the one for package contents | the Receivers table of `/docs-for-agents` (step 4). Genre rules the repo states in prose (CLAUDE.md, an ADR) outrank it. The skill **must say** it found no table — a silent default is indistinguishable from a found one |
| Integration branch | `--branch`, else the first existing of `origin/staging`, `staging`, origin/HEAD's branch, `origin/main`, `main`, `origin/master`, `master` | upstream of the current branch, else `HEAD` |
| Code trees (where the package is cited) | env `SPECKIT_CODE_TREES` (`:`-separated), else the repo's `.specify/code-trees.conf`, else `code-trees.conf` next to the script | the list in `common.sh` covering PHP/JS/Go/Python and monorepos; only directories that exist are used. Every scan prunes `vendor`, `node_modules`, `.git`, `storage/*`, `public/build` and other dependency/build dirs (`SPECKIT_PRUNE_*` in `common.sh`) |
| Documentation map (where the moved contract gets its line) | the map section of `CLAUDE.md` or the file it `@imports`. With `.claude/rules/` present: a line whose trigger names code goes to the rule whose `paths:` cover that code (two contexts — the first one named, its `paths:` widened); the map section takes only an intent with no file; no rule fits — create one in the existing rules' format (`paths:` frontmatter, `# <Topic> — open this when you touch that`). A placement rule stated in the map's own header outranks this one | skipped with a warning |
| Neighbour repos for the "another team" gate | env `SPECKIT_NEIGHBOUR_REPOS` (`:`-separated paths), else the repo's `.specify/neighbours.conf` (one path per line), else `neighbours.conf` next to the script | empty — gate skipped |
| Release folder | `--release-dir` / env `SPECKIT_RELEASE_DIR`, else the first backticked path in a genre-table row mentioning release (a file path yields its directory; cut at the first `<placeholder>`), else `deployment/releases` if it exists | `--release TAG` fails the `release-folder` gate with that message; without `--release` nothing is checked and closed release records are not excluded from the reference gate |
| Release closing procedure | `README.md` in the release folder, if present | `--release` is only written to the journal |
| Journal | always `specs/RETIRED.md` — Spec Kit's own folder, not a repo convention | created on the first event |

The journal is not a numbering source: package numbers come from get-id, which never reissues one,
so retiring the top package cannot roll numbering back. The journal's `NNN-slug` pairs still decide what the
hook refuses to resurrect: a live package is never judged by another package's rows under its number.

A repo without `specs/` — exit 2: there are no Spec Kit packages here. A missing `.specify/` does
not block the work: the skill reads directories and the journal, not the Spec Kit install.

## Boundaries

- **Never orchestrated.** The layout needs the author's approval before anything moves, and the
  removal needs it again before `git rm` — an unattended bundle has neither.
- **Moves nothing without approval.** The agent proposes, the author decides.
- **Does not edit merged ADRs.** It only proposes a `Correction` line.
- **No commit without confirmation, and never a push** (remove step 6).
- **Does not judge dissolve completeness mechanically.** The journal gate records that phase 1
  happened; that it was complete is the author's confirmation. `grep` sees references, not
  measurements.
