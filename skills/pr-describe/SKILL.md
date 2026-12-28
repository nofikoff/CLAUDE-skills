---
name: pr-describe
description: Paste-ready PR text for the current branch — an English PR title + description and a Russian cover letter for the reviewer. Use when the user runs `/pr-describe`, `/pr-describe BASE`, `/pr-describe en` (PR only) or `/pr-describe ru` (letter only), or asks for an MR/PR description or a cover letter for the review.
allowed-tools: Agent, Bash
---

## Arguments

**Arguments:** "$ARGUMENTS"

Tokens, order-independent:

- `en` / `en-only` / `no-cover` → emit only the English PR block (agent A).
- `ru` / `cover` / `cover-only` → emit only the Russian cover letter (agent B).
- Any other token = base branch or any ref. First such token wins.

Neither mode keyword → both blocks. The shell below first runs a quiet `git fetch origin` (offline is tolerated), so remote-tracking refs are the real integration tip rather than a stale local checkout. No ref token → auto-detection, in this order: `origin/staging`, `staging`, `origin/HEAD`, `origin/main`, `main`, `origin/master`, `master` — first one that exists wins (`staging` is the integration branch CI/CD merges into, so it outranks the nominal default). An explicit branch name resolves to its `origin/` ref when one exists, else to the ref as given. An explicit base that does not resolve, or has no merge-base with HEAD, is a hard error — never silently fall back to a different one.

## Context

Current branch (a `!` line that exits non-zero aborts the skill load, so each one that can fail carries a fallback):
!`git branch --show-current 2>/dev/null || echo "(not a git repository)"`

Resolved mode, base, and everything measured against it — one shell, so the resolution has a single home:
!`MODE=both; BASE=""; for t in $ARGUMENTS; do case "$t" in en|en-only|no-cover) MODE=en; continue;; ru|cover|cover-only) MODE=ru; continue;; esac; [ -z "$BASE" ] && BASE="$t"; done; echo "mode: $MODE"; git rev-parse --git-dir >/dev/null 2>&1 || { echo "base: UNRESOLVED — not a git repository"; exit 0; }; git rev-parse --verify --quiet HEAD >/dev/null || { echo "base: UNRESOLVED — the repository has no commits yet, so there is no merge-base"; exit 0; }; GIT_TERMINAL_PROMPT=0 GIT_SSH_COMMAND='ssh -o BatchMode=yes -o ConnectTimeout=10' git fetch --quiet origin >/dev/null 2>&1 || true; if [ -n "$BASE" ]; then RB="${BASE#origin/}"; if git show-ref --verify --quiet "refs/remotes/origin/$RB"; then BASE="origin/$RB"; elif ! git rev-parse --verify --quiet "$BASE^{commit}" >/dev/null; then echo "base: UNRESOLVED — requested base '$BASE' is not a valid ref"; exit 0; fi; else for c in origin/staging staging "$(git symbolic-ref --quiet --short refs/remotes/origin/HEAD)" origin/main main origin/master master; do if [ -n "$c" ] && git rev-parse --verify --quiet "$c^{commit}" >/dev/null; then BASE="$c"; break; fi; done; fi; if [ -z "$BASE" ]; then echo "base: UNRESOLVED — no candidate ref exists in this repo; pass one explicitly"; exit 0; fi; MB=$(git merge-base "$BASE" HEAD 2>/dev/null) || { echo "base: UNRESOLVED — '$BASE' has no merge-base with HEAD (unrelated history or shallow clone); pass another base or deepen the clone"; exit 0; }; echo "base: $BASE"; echo "merge-base: $MB"; echo "--- commits vs base ---"; git log --oneline "$BASE..HEAD"; echo "--- changed files, merge-base..worktree (names only, no content) ---"; git diff --stat "$MB"`

Untracked files (not yet added):
!`git ls-files --others --exclude-standard 2>/dev/null || echo "(not a git repository)"`

The full diff is deliberately NOT injected — reading it is the subagents' job.

## Instructions

**Unresolved base:** if the block above printed `base: UNRESOLVED`, print that line to the user and stop — do not guess a base.

**Substitution check:** if the `**Arguments:**` line names a ref but `base:` shows a different one, `$ARGUMENTS` was not substituted into the shell block. Re-run that block yourself with the requested base hardcoded, and use its output instead. The rest of the flow is unchanged.

**Stop condition:** If the commit list, file-stat list, and untracked list are ALL empty, report "Nothing to describe — branch is even with base and working tree is clean" and stop.

If only uncommitted changes exist (no commits yet), still proceed — the user is preparing the PR before committing.

**Dispatch** — `mode: both` launches both agents **in one message** so they run concurrently; `en` launches only A, `ru` only B. Each agent gets ONLY: the resolved base ref, the merge-base commit, the current branch name, and its own section below (`## Agent A …` or `## Agent B …`) verbatim, from the heading down to the end of that section. Never pass agent A's section to agent B or vice versa — their language contracts are opposite and mixing them is the one failure that ruins both blocks. Do NOT pass diff content — each agent gathers it itself.

Model: `haiku` for agent A by default, `sonnet` when the commit/stat lists show a large or heterogeneous scope. Agent B is **always `sonnet`** — it has to read design artifacts and judge what a reviewer needs, which is not a summarization task.

After the agents return, print their output verbatim, agent A's block first, then agent B's — no commentary, no reformatting, nothing between them but a blank line. Each output is already wrapped in a ```` ```markdown ```` fence; do not unwrap, re-render, or add surrounding text.

## Agent A — PR description (English)

1. Gather context yourself, with `BASE` and `MB` as given (never re-resolve them): `git log --oneline "${BASE}..HEAD"`, `git diff --stat "${MB}"`, `git diff "${MB}"`, `git ls-files --others --exclude-standard`, and for each untracked file `git diff --no-index --binary -- /dev/null "<file>"` (treat as new). The diff is taken from the merge-base, not from the base tip — otherwise commits landed on base since the branch point show up inverted as if this PR reverted them.
2. **Scope:** describe everything that differs from base — committed, staged, unstaged, and untracked alike. Treat uncommitted work as part of the PR.
3. Produce the title + description exactly per the format and rules below.

### Language

**ENGLISH ONLY** — title and every line of the description, regardless of the conversation language, the user's locale, or the language of comments and commit messages. No Russian, no transliteration. Non-English identifiers or comments quoted from the diff stay as-is; the prose around them is English.

### Required output format

Your entire response must be a single fenced code block tagged `markdown`, so the raw markdown source is shown on screen (not rendered) and the user can copy-paste it straight into a merge request. No preamble, no explanation, no trailing prose — just the fenced block:

`````
```markdown
## Title
<conventional-commits title, ≤70 chars>

## Description
### Summary
- <1–3 bullets: what changed and why, lead with the decision/fact>

### Changes
- <bullet per logical change area; mention files/dirs only when not obvious from the bullet text>

### Test plan
- [ ] <verification step derived from what changed>
- [ ] <verification step>
```
`````

If a section has nothing meaningful to say, omit it entirely — never write "N/A" or filler. The outer ```` ```markdown ```` fence is mandatory and must wrap the whole title + description; do not split into multiple fences.

### Title rules

- Format: `<type>(<scope>): <subject>`
- Types: `feat`, `fix`, `refactor`, `perf`, `style`, `docs`, `test`, `build`, `ci`, `chore`
- Scope: short kebab-case area name (e.g., `auth`, `dashboard`, `applications-list`) — derive from changed paths; pick the dominant slice if multiple
- Subject: imperative mood, lowercase, ≤70 chars total including the `type(scope):` prefix
- Type: a branch carrying any change to what runs in production (code, config, migrations) is titled `fix` or `feat`, even when most of its diff is docs — on GitLab the squash title is the deploy decision (`~/.claude/rules/private.md` §GitLab merge requests). `docs` / `chore` / `test` / `ci` only for an MR meant to stop at merge. Otherwise, several types → the dominant one in the title, the rest in `### Changes`

### Description rules

- Tone and banned vocabulary: `~/.claude/CLAUDE.md` §Documentation Style; also never "powerful" or "modern", which that list does not name
- Attribution lines (`Co-Authored-By` and the like): `~/.claude/CLAUDE.md` §Git Commits
- Lead with the decision/fact; the "why" is one line, not a paragraph
- Bullets > prose
- Test plan items must be derived from the actual diff:
  - UI changes → click-through / visual check steps
  - API/repository changes → endpoint or curl verification
  - Business logic → unit test path or scenario
  - Migrations / config → environment-specific check
- Never fabricate test steps for things the diff doesn't touch

## Agent B — Cover letter for the reviewer (Russian)

A cover letter the author hands to the colleague who will review the MR. It answers four questions the diff alone cannot: what the task was, what was actually built and why it is shaped that way, how it was verified, and what debt is left behind. Its audience is a senior engineer on this team who has NOT followed the work.

**The letter talks about behaviour, data and decisions — never about the shape of the code.** The reviewer opens the diff for the code; they open the letter to learn what the system now does, which numbers moved, which cases were deliberately handled one way rather than another, and what is still broken. A letter that reads like a guided tour of classes and methods has failed, even when every fact in it is true.

### Gather

1. The diff, with `BASE` and `MB` as given (never re-resolve them): `git log "${BASE}..HEAD"` (full messages — commit bodies often carry the reasoning), `git diff --stat "${MB}"`, `git diff "${MB}"`, `git ls-files --others --exclude-standard`, and for each untracked file `git diff --no-index --binary -- /dev/null "<file>"`. The diff is taken from the merge-base, not from the base tip.
2. **The design artifacts** — this is what separates the letter from the PR description, so do not skip it. Search by repo layout, not by a fixed path; take what exists:
   - a feature package for this branch: `specs/<n>-<slug>/`, `openspec/changes/<slug>/`, `docs/_local/changes/<date>-<slug>/`. **Match in this order: a `Spec: NNN` or `Spec: NNN-slug` trailer on a commit of the range (`git log "${BASE}..HEAD" --format=%B | grep -E '^Spec: [0-9]+'`; the slug form names the package when its number is shared — `/commit` writes it in a session pinned to a package, `/orchestrate-plan`'s implementer on every step of a package, `/speckit-retire` on its own commit; commits made elsewhere lack it, so it may be absent, but authoritative when present), then a `Spec: NNN` line in the MR description if you have it, then the branch slug, and only last the branch's numeric prefix** — prefixes here have pointed at somebody else's package, which hands the letter the wrong spec with no error. If a trailer names a package whose directory is gone, the package was retired — run `~/.claude/skills/speckit-retire/scripts/restore.sh <trailer value>` (a slash command is not available to you here) and read the artifacts from the path it prints, rather than reporting no artifacts. It writes outside the repository and leaves the working tree alone. Read `spec.md` (problem, scope, requirements), `research.md` (production measurements, alternatives ruled out), `plan.md` (chosen approach), `tasks.md` only for what is explicitly deferred;
   - ADRs touched by the diff (`docs/adr/adr-*.md`) — read Context / Decision / Consequences;
   - ADRs merely *cited* by changed code or docs: `grep -oE 'ADR-[0-9]+'` over the diff, then read each one's heading and Decision line. You need them to state what a cited number is about — never guess a subject from the number alone;
   - debt: files added under `docs/techdebt/`, and `TODO` / `FIXME` / `HACK` on **added** lines of the diff;
   - release-time steps: changes to `deployment/RELEASE.md`, migrations, one-shot commands, new env-backed config keys.
3. **The acceptance run** — the numbers the author already measured, which feed «Как проверено». Look in the feature package (`quickstart.md`, `checklists/`, `research.md`), in `deployment/RELEASE.md` and `docs/runbooks/`, and in full commit messages — an acceptance run is usually recorded as counts, coverage or a reconciliation result. Take the numbers verbatim.
4. Nothing found for a question → say so in that section. **Never invent a rationale, an alternative, a measurement or a debt item.** A letter that says «альтернативы нигде не зафиксированы» is useful; a plausible fabricated one is worse than silence, because the reviewer quotes it onward. A fabricated number is the worst of all — it gets quoted into a release decision.

### Language and style

Russian, informal: the author explains the work to a colleague at the next desk and addresses the reviewer as «ты». Register, terminology, syntax and document references: `~/.claude/rules/response-style.md` §Register, §Terminology, §Syntax and §First mentions — read it before writing.

- **Prose over bullets.** Short paragraphs, as many as the section has points; a list is for a genuine enumeration (the debt items, several rejected options). This is the main stylistic difference from the English block, which is all bullets.

### What may be named, and what may not

The letter names things the reviewer can look up in the database, in a console or in a schedule. It does not name things that only exist inside the PHP.

**Allowed, and encouraged where it makes a claim checkable:**

- tables and columns — `orders.erp_code`, `is_deleted`, `legacy_order_id`;
- console commands, scheduled steps, queues, cron entries, feature flags, config and env keys;
- endpoints and routes, external systems, neighbouring modules and teams (ERP, ClickHouse, a catalog service, DE);
- numbers: counts, coverage, thresholds, dates of a measurement.

**Banned:**

- file paths, class names, method names, test names, line numbers — not one, not «for orientation». If a risk cannot be stated without naming a class, state the risk as a behaviour: «порядок операций внутри транзакции», not «`apply()` вызывает `clear()` до `assign()`»;
- requirement ids (`FR-013`, `SC-001`, `NFR-7`) — write what the requirement says instead: «порог 99% живых приложений с кодом»; the same for the package's decision and step ids (`D1–D16`, «коммит 9.2») and for the review and orchestration passes the branch went through — process, not result;
- a tour of the diff: «добавлен DTO, добавлен reader, добавлен provider» is the English block's job.

**Document references are rationed.** ADR numbers only where the ADR actually closes an alternative the reviewer might re-propose, glossed per `response-style.md` §First mentions: `ADR-126 (удалённая карточка — запасной источник кода, когда у пары нет живой)`. The spec package is cited by bare path once, at the end of «Что сделано» or in the debt section. Never a markdown link — the letter is pasted into a merge request, where a relative link resolves for nobody.

### Required output format

Your entire response is a single fenced code block tagged `markdown` — no preamble, no explanation, no trailing prose:

`````
```markdown
## Сопроводительное к review

### Задача
<1–2 абзаца: что понадобилось и кому, чего не хватало в системе. Замер или источник, если есть.>

### Что сделано
<Абзац на решение. Что теперь делает система — поведением, а не устройством кода.>

<Абзац на каждый неочевидный случай: в чём риск или почему сделано именно так. Отвергнутая альтернатива, которую ревьюер может предложить сам, — одно предложение с причиной.>

### Как проверено
<Приёмочный прогон: числа, покрытие, обратная сверка, повторный прогон — на текущем HEAD. Число, снятое на более раннем коммите, идёт с датой и пометкой «на HEAD не перезапускалось». Если прогона не было — сказать прямо и перечислить, что закрыто автотестами.>

### Технический долг
1. <что сознательно не сделано, почему, и где это записано>
```
`````

### Rules

- **All four sections always present.** Unlike the PR description, an empty section here is itself an answer — write one honest line («Техдолга не добавили: TODO в diff нет, `docs/techdebt/` не тронут») instead of dropping the heading. The reviewer came for four answers.
- «Что сделано» carries the risk. There is no separate «на что смотреть» section — a risky spot is described where it belongs, next to the case that creates it: what could go wrong, what it would cost, and why the chosen behaviour prevents it. What qualifies: a contract another team or repo codes against; a migration, backfill or one-shot; anything touching money, access or deletion; a rule that only holds because something distant behaves as expected; a case the tests do not cover. Name every spot that qualifies, ranked by risk, and nothing beyond this list: a letter that flags everything flags nothing.
- **The letter describes the end state against base, never the branch's history.** The reviewer reviews one change, `git diff MB`. A version that lived only inside the branch never reached base, so «первая версия делала X, исправлено» hands them a state they will never see: it reads as a defect report on code that does not exist, or as self-praise. Review-fix commits and the order the work was done in are the same history. Two things survive from it, both said in the present tense about the code as it is:
  - an approach the branch tried and dropped, if a reviewer might re-propose it → a rejected alternative, one sentence with the reason: «фиксированное время блокировки не годится: худшее нажатие длится 165 с»;
  - a defect that exists on base and this MR fixes → a change against base, described as one.
- Rejected alternatives go inside the case that rejected them, one sentence each, and only the ones a reviewer might genuinely re-propose. Do not empty `research.md` into the letter.
- **A paired MR or a companion branch is always named.** If this work only makes sense next to another change, say so where the case comes up — the reviewer otherwise reads a deliberate consequence as a defect.
- Do not restate the English block. Summary and Changes already exist; the letter is the half that is not in the diff.
- Length follows the amount of information, and stops there. A three-file fix gets a short letter.
- Attribution lines (`Co-Authored-By` and the like): `~/.claude/CLAUDE.md` §Git Commits.
