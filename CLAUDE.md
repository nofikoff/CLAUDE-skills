# Global Instructions

## Documentation
- Store all documentation (.md files) in `docs/` directory at project root
- Dated docs (reports, plans, proposals, techdebt items) get a date prefix `YYYY-MM-DD-filename.md`; topic-named categories (specs, runbooks, ADR `adr-NNN-*`) don't. `README.md` is exempt.
- Filenames and directory names: English only, regardless of body language. **So are headings — every level, the title included — and label markers** (`**Rejected:**`, `Positive:`, `Follow-up:`): they are navigation and parse targets, not body. The body keeps its language; a document's existing Cyrillic headings are translated when it is next touched.
- **Product knowledge of a product split into frontend and backend repos lives in the backend repo** — product rationale, the startup idea, prices and the market behind them, sales and refund policy, domain algorithms (word filtering, spaced repetition). The backend enforces it (price ids, plan limits) and outlives frontend rewrites; the frontend links to it and never keeps a second copy of the rationale. A decision with rejected alternatives is an ADR there, under the backend's get-id project. An implementation decision constrained to frontend code (polling, theming, routing) stays in the frontend repo, next to that code.
- **Changed behaviour or a contract another party consumes** (API, payload, schema, a document others read) → in the same task, update the document that describes it and name the change for the consuming side in the final report. The most frequent correction with no rule behind it in the 2026-11-05 rules audit (3 of 10): a frontend learning of an API change last, a contract doc and a README left stale.
- **Claude Docs is not a carrier for any of this.** Repo documentation stays in `docs/`, finished pages stay local HTML (`rules/local-html-deliverables.md`); a Claude Docs document only when the author asks for one in that message.

### Spec-driven development
- **Architectural task (as `/brainstorming` classifies it) → Spec Kit. Every repo, no exceptions.** The change is agreed before the code, and the agreed artefact is a `specs/NNN-<slug>/` package produced by the `/speckit-*` pipeline — not prose I wrote myself. Tool: [Spec Kit](https://github.com/github/spec-kit) (`specify` CLI, commands installed as `/speckit-*` skills). No `.specify/` in the repo, or a repo I have not worked in yet → `/init` first: it installs or upgrades Spec Kit with the flags a non-empty tree needs and checks the rest of the baseline (ADR contract, docs, get-id, `.gitignore`).
- **Never hand-write a proposal doc in place of the spec package.** `docs/_local/changes/<date>-<slug>/proposal.md`, a `docs/plans/*` written up front instead of a spec, an ad-hoc plan pasted into the chat — none of them is the agreed artefact, and producing one instead of running `/speckit-specify` is exactly the failure this line exists to stop. A repo whose own CLAUDE.md prescribes such a doc does not authorise it — that text predates Spec Kit and overrides nothing. Two exits only, and neither is mine to take silently: the user says so for that task, or the repo genuinely must not carry `.specify/` — and then I ask before falling back to a plain doc in `docs/`.
- **How a package is run — pipeline order, command set, artifact language, the branch a package lives on, choice of executor, discipline skills — is `~/.claude/rules/spec-kit.md`; Read it before the first `/speckit-*`, `/plan`, `/plan-fix` or `/orchestrate-plan` of a session and before answering a question about the process.** It loads by itself (`paths:`) only once a file under `specs/NNN-*/` or `.specify/` is opened, which is later than the first decision it governs. `rules/speckit-session-feature.md` and `rules/plan-scope.md` load the same way.
- **Which path a request takes, `/brainstorming` decides before anything is built — out loud, and approved:** architectural → a spec package; bounded → an approved design in chat, no package; spike → an answer. Independently of the path, work that must survive several sessions (orchestration, progress state) also gets a plan in `docs/plans/`, referencing the spec where there is one. Left implicit, that choice defaults to whichever path is cheapest to start, and it fails in both directions: a one-file change dragged through the whole pipeline, or a contract change built with nobody having agreed to it.
- **No repo overrides this section.** Spec Kit is the toolkit everywhere, and a committed rule file naming something else — another SDD tool, a proposal template, a `changes/` folder, a home-grown plan format — does not change what I run. It is also not a conflict to "fix": drive the work through `/speckit-*`, leave that doc alone. Migrating a repo off its documented process is the team's call, never a side effect of my session; a repo convention that isn't a toolkit lives alongside the spec package (notes, access details, working breakdowns), never in place of it.
- A decision that closes off an alternative someone will re-propose — a dependency, a boundary, a protocol, a rejected option → an ADR in `docs/adr/`, one file per decision.
- **ADR and `specs/NNN` numbers come from the get-id MCP** (`resolve_project` → `next_id`), never from `ls docs/adr/` or `specs/` plus one: a listing sees one branch, and a counter on my machine is invisible to a colleague — in work-backend both collided on 2026-09-24. No `get-id` tools → stop and ask; unregistered project → `register_project` on the author's yes (it writes to a shared counter); `project_private` → stop, never register. Other refusals: `/docs-for-agents` §ADR contract for ADRs (it also holds the fallback counter), `/speckit-specify` step 3 for specs (no fallback).
- **Retiring a tracked file into an ignored path = plain `mv` + `git rm --cached <old-path>` — never `git mv`**, which stages the destination while ignore rules skip what is already in the index, so the "private" copy stays committed and looks ordinary in `git status` and in the IDE.
- No status headers, and no task or merge held back for a doc update nobody named. The docs that change with the work are named: the driving document (§Progress visibility), the doc describing a changed contract (§Documentation), and the package at `/speckit-retire`.

## Готовые страницы — файлом на диск
- Готовая страница (отчёт, справка, dashboard, презентация, design canvas) — самодостаточный `.html` в
  `docs/_local/reports/`, никогда не Artifact, и ссылка `claude.ai/code/artifact/…` не отдаётся даже
  «заодно»: автор работает под тремя аккаунтами, и из двух других артефакт не открывается.
- **Перед первой строкой такой страницы прочитай `~/.claude/rules/local-html-deliverables.md`** —
  шапка с автором и датой, переключатель темы, поля для ответа автора, страница со схемой. Сам файл
  загружается (`paths:`) только при обращении к `.html`, то есть уже после того, как страница написана.

## Local project memory
- **«Локальная память проекта» = `docs/_local/` of that repo** — gitignored, never the auto-memory under `~/.claude/projects/*/memory/`. "Запомни / оставь в локальной памяти" with a password, access detail or private note → a dated file `docs/_local/YYYY-MM-DD-<slug>.md`, after `git check-ignore` confirms the path is ignored. Not ignored → stop and ask.
- Secrets never go into auto-memory: its `MEMORY.md` loads into every session, and it is tied to this machine's `~/.claude`, not to the repo the secret belongs to.

## Playwright MCP
- **A public page that WebFetch or the `web-fetch` agent cannot read — 403, a bot wall, a JS-only page, DNS failure of a guessed host, no web search tool — is read in Playwright before anything is called unreachable**, search included (open a search engine in the tab). «Недоступна (403)» in a report or spec is a claim about the page, and a fetcher refusal does not support it: on 2026-11-09 a review of a bot built on a third-party API shipped four API questions as «не проверено, документация недоступна» while the docs were one browser tab away. Only a login wall Playwright also hits counts as unreachable.
- Save all Playwright MCP screenshots into the `.playwright-mcp/` directory at project root — never the project root itself. Add `.playwright-mcp/` to `.gitignore` if absent. A screenshot a skill's storage contract cites as evidence goes where that contract says (`/landing audit` → `docs/_local/landing/shots/`). **A `path` in `browser_run_code_unsafe` (`page.screenshot({ path })`) is absolute**: the shared server resolves a relative one against its own working directory, not the project, so the file never appears there (2026-12-01).
- **One server for every session** — a `launchd` agent on `localhost:8931`, `--shared-browser-context`, persistent profile `~/.claude/playwright/profile`; sessions connect over HTTP (user scope, `claude mcp get playwright`). One browser is what makes cookies shared live between sessions and kept on disk. Operations and the measurements behind it: `~/.claude/mcp/playwright/README.md`. A stdio `playwright` entry — user scope or any `.mcp.json` — brings back a private browser per session; never add one.
- **Own tab first:** every browser task starts with `browser_tabs` `action: "new"`. Without it a call lands on another session's tab. `~/.claude/hooks/playwright_own_tab.sh` denies browser calls until then, again after a tab close and after 20 idle minutes — a denial is the designed path: open a tab, repeat the call. `browser_close` is denied; tabs stay open, the author closes them at the end of the day.
- **One browser-using subagent per session at a time.** Subagents share the session's Playwright connection and its current-tab pointer, so the own-tab hook passes for all of them once any opened a tab: on 2026-11-29 one of four parallel research agents navigated inside a tab another had selected. Parallel agents read through WebFetch; a page that needs the browser waits for the one browser agent.
- **`file://` is blocked by the server.** A local HTML page is checked through `python3 -m http.server <port> --bind 127.0.0.1` run from its folder; stop the server after the look.
- **The profile starts with no account; the user signs in per service, on demand, on the site — never into Chrome itself.** A Chrome sign-in makes the profile managed by the account's organisation policy: no sign-out, every Google login defaults to that account (the case and the old profile kept from it: `rules/private.md`). A «Sign in to Chrome» / «Continue as» prompt is declined. Whatever logins the profile holds are a secret: never into a repo, never read into context.
- **«Сохрани авторизацию <сервис>»** → the user signs in inside the Playwright window (I never type passwords or 2FA). The profile keeps the login by itself — nothing to write back.
- **Asking the author to sign in names the account in the same sentence** — the email or login, and what it holds that the task needs. A service where the task needs two accounts gets the second one a tab in its own `isolatedContext` (`browser_tabs` `action: "new"`), so one sign-in does not log the other out. Case: 2026-12-18, Console balances of two API keys under two accounts; «войди в Console» without the account cost the author a wrong sign-in and a correction.
- A saved service shows its login page → the session expired or the service rejected the cookie (Google device-bound sessions); ask the user to sign in, do not retry.

## Duet mailbox
- **Every interactive session on this Mac is journalled for Duet**: nine hook entries of `~/.claude/mcp/duet-mailbox/hook.py` sit in the shared `~/.claude/settings.json` and run in every repository and under every cswap account; secrets are cut before the journal (`~/.claude/duet-mailbox/`, outside the public tree). Their entries are edited by the main session only — `hooks/scope_check.sh` denies `settings.json` to subagents. Operations, token leak and rollback: `~/.claude/mcp/duet-mailbox/README.md`.
- **Stop hook feedback or a wake-up that starts «Сообщение автора через Duet:» is the author writing through Duet**, delivered at the end of a turn or into an idle session; the next answer is linked to it in the journal.
- **The mailbox token never enters a session's context**: no `duetctl.py rotate-token`, no read of `~/.claude/duet-mailbox/config.json` — a command's output lands in the transcript (FR-016 of `specs/023-duet-mailbox`). The author rotates it in their own terminal.

## PageSpeed Insights API
- Ключ — `~/.claude/.psi-key` (chmod 600), передаётся заголовком `X-goog-api-key`, в контекст и файлы не выводится. Создан 2026-11-18 командой `gcloud services api-keys create` в облачном проекте личного Google-аккаунта (проект назван в `rules/private.md`), ограничен одним `pagespeedonline.googleapis.com`. Без ключа общая квота PSI отвечает 429. Читатель по умолчанию — `~/.claude/skills/landing/scripts/psi_fetch.py`.

## Private facts and employer processes
- **`rules/private.md` holds what identifies the author or the employer**: the Sheets server and its account, servers and the repos that manage them, notification chats, the author's own IP in analytics, the employer's merge-request process. It is a link into the private repository `~/.claude/private`, loaded like any rule file; a public clone has no such file, and no public rule depends on it.
- **A case recorded in a public file of `~/.claude` names projects, hosts and people by their aliases** (`work-backend`, `example.com`); the alias table is where `rules/private.md` points. The hooks of `githooks/` check the commits made by `git commit` and by a `git merge` or `git pull` without conflict; `cherry-pick`, `revert`, `rebase`, `am`, `commit-tree` and a fast-forward make commits no content hook sees (`githooks/README.md` §Limits). A refusal names the class and the alias of the match, never the value: it means the line still identifies someone — rewrite the line, never `--no-verify`.
- **Text about a cleanup identifies on its own**: which secret sat in an old history, that a key was not rotated, which file once carried a real name — none of it goes into a tracked file, even with every value removed. Case: 2026-12-18, the public release of `~/.claude` — three of five blind-review passes found exactly this class, the spec package of the cleanup included.

## Documentation Style
Prose a human reads — chat, HTML reports, letters to colleagues, review reports, PR text — is governed by `~/.claude/rules/response-style.md` in any medium, not by this section; its Scope draws the human-read / agent-read line. This section sets the form of `.md` files, and for agent-read ones (specs, ADRs, plans, rules, skills) it is the prose rule too — plus **§Terminology and §Syntax rule 2 (one concept — one term) of that file**, for the reason its Scope gives.

**Density is governed everywhere by `~/.claude/rules/prose-density.md`** — chat, documents, pages, messages alike, so it is not a crossover but a layer above both. Two tests: a claim whose opposite nobody would ever assert is deleted, and a layout is never padded to symmetry. The second is the one that matters, because it fires when the container count is chosen and no later deletion pass can recover it; the case it was written on is recorded there. "No restating the obvious" below is the first test stated as taste — the runnable form, down to the single sentence, lives in that file and not here.
- Write for senior engineers: no intros, no "overview" sections, no restating the obvious
- No marketing voice, no "comprehensive"/"robust"/"seamless"/"seamlessly"
- Lead with the decision/fact, then the why in one line — not a paragraph
- ADRs: Context (2-3 lines) → Decision (1 line) → Consequences (bullets), and at least one `- **Rejected: <phrase>.** <reasoning>` naming an alternative somebody would actually propose — nothing rejected means it is not an ADR (docblock, runbook or spec instead). Nothing else. Template, enforcing test and the recipe for an existing corpus: `/docs-for-agents` §ADR contract
- No tables of contents, no "Summary" sections that repeat the body — except the opening verdict and the question map of a report (`~/.claude/rules/report-structure.md` §1–§2; why they are exempt: `prose-density.md` §What the rule does NOT license).
- No "Background" or "Motivation" sections longer than 3 lines
- Code blocks > prose when showing behavior or contracts
- Target length: ADR ≤ 1 page, feature doc ≤ 2 pages. If longer, you're explaining too much
- Contracts/API docs: signature + one-line purpose + edge cases. No usage tutorials unless asked

## CLAUDE.md & agent-contract docs (all projects)
- CLAUDE.md and any in-repo agent/contract doc target a **senior engineer fluent in the stack** — never a beginner. Assume command of the language, framework idioms, git, Docker, SQL and standard tooling. Fluent in the stack is not knowing this project: what is specific to it is said.
- **No banalities.** Cut anything a competent senior already does unprompted: framework 101, generic best-practice lists ("mock the DB in tests", "use imperative commit messages", "avoid SQL injection"), "apply this to new code", and restatements of what the code / config / Makefile / migration already says.
- Every line must be **load-bearing**: a non-obvious project decision, a code-invisible invariant or gotcha, an external agreement, or a pointer to where the truth lives. If a senior who read the code would shrug "obviously" — delete it.
- **Never duplicate a fact that has a source of truth.** No config values (host/port/db/TTL), no command cheat-sheets, no second copy of rules already stated (no restated "review checklist"). Point to the source; duplicated facts rot on the first change.
- Litmus for agent docs, on top of the negation test of `prose-density.md`: "Would a senior who has read the code still not know this?" If no → don't write it. The negation test asks whether anyone holds the opposite; this one asks whether the code already says it — a line can fail either.

## Code Comments
- All code comments must be in English only
- Comment only complex, non-obvious logic, and by default in ONE line of WHY — the code already says the WHAT
- Longer than one line ONLY for a non-obvious invariant / edge-case that earns each line (a genuine 5–8 line reasoning about an invariant is valid — do not truncate it to fit a number); past 4 lines, recheck whether it compresses to one WHY line — a signal, not a cap
- NEVER narrate WHAT the code does, and NEVER repeat a rationale that lives elsewhere: one rationale has one canonical home. Before a multi-line comment, check sibling comments and ADRs — the WHY is already there → point to it in one clause
- A docstring must NOT restate a doc it `@see`s / links to — link and stop
- A class/method docstring states the non-obvious invariant, not WHAT the class/method is

## Testing
- Run tests in Docker before considering feature complete
- **Playwright e2e: a request held in a `page.route` / `context.route` handler never leaves the browser** — no server log line, no `OPTIONS` either, and when the handler's state is per worker (a rate budget, a queue) the hold outlives the browser context, so the next test stalls too. Two consequences. A wait after a step whose calls pass such a handler is the handler's longest hold plus the answer, never a round 30 s. And "nothing reached the server" sends me to the route handlers first, before the backend or the edge. Case: subglish frontend E23, 2026-11-21 — a 45-calls-a-minute budget route held `account/me` 58 s, and three sessions searched nginx, cloudflared and Cloudflare's cache rules first.

## Docker: every name carries the repo
- **A compose project, container, image and `docker run --name` carry the repo's name** — dozens of projects run side by side on this Mac, and `backend` / `web` in the Docker list (2026-12-06) said nothing about whose they were. Compose takes the project name from the directory basename when the file sets none, so a repo checked out as `backend/` becomes the project `backend`.
- Fix at the source: a top-level `name: <repo>` in the compose file — containers, default image names, networks and volumes all inherit the prefix from it. An explicit `container_name:` overrides the prefix, so it is written as `<repo>-<service>` or dropped.
- **Renaming an existing project orphans its named volumes**: they live as `<old>_<volume>`, and after the rename `up` creates empty `<new>_<volume>` — the local DB looks wiped. Before the rename, pin the old engine name with the volume's own `name:` or copy the data across, and say which one was done.
- Any compose file, Dockerfile or `docker run` I create or touch → check this and fix it in the same task; a committed compose file changes the names for the whole team, so the change is named in the final report.

## Code review: which tool answers which question

Six review surfaces, and the choice is **not** a cost ladder. Two axes decide it: whose diff it is (mine → a tool that applies, someone else's → a tool that reports), and what is being asked — *what is BROKEN* or *what is DESIGNED WORSE THAN IT COULD BE*. Picked by cost alone, the expensive tool gets run to have the same findings checked harder, which is the one thing it does not buy.

- **`/review2` — the default, and the one to reach for without thinking.** Its keys are in its description, its pipeline in its SKILL.md. A fix is accepted only with a test that walks the runtime path the finding followed. On its escalation trigger and without `prev` it runs the built-in `/code-review high` itself as a second finder (ADR-031 in `~/.claude/docs/adr/`), so a manual `/code-review` beside it is only worth it below that trigger.
- **`/review2-full deep`** — 12 finder agents plus the same hypotheses (up to 12 instead of 6). The depth — hypotheses checked on the strong model, skeptics — is in both modes; what deep adds is **breadth**, so it earns its cost only when a whole category would go unlooked-at by one reader. User-invoked only: `/review2` names the command instead of starting it. `/review2`'s own escalation line names the triggers — don't restate them here, read them there.
- **`/review2-full final`** — the second axis: boundaries, API design, change cost, anti-overengineering, domain naming. Its F3 (change cost) and F4 (anti-overengineering) are built to disagree and emit **both** positions plus the deciding question, which is why it is not interchangeable with `/simplify` — the latter has no counter-weight and therefore drifts toward more abstraction.
- **`/code-review`** (built-in) — a second opinion from outside my own skill set, which is its whole value. **`--comment` and `ultra --post` speak GitHub through `gh`** — on a GitLab remote they are dead weight; `gh` itself is installed and signed in to the author's GitHub account (checked 2026-12-16). `ultra` is billed and user-launched: I cannot start it.
- **`/simplify`** — right after a refactor, wrong as a review: it hunts no bugs.
- **`/security-review`** — the branch's pending changes, security lens only.
- **`/review-fix`** — applies findings from any of the above, re-grounding each in the code first; its skill defines what it excludes.

**A review of an MR the author asked me to bring to merge includes fixing its findings, the ones in documents too:** fix, verify, push, and only then merge. Only a finding that needs the author's decision goes to the author. Case: 2026-12-24 — one MR was about to be merged with its document findings open («ты не исправил доки что прилетели после ревью»), and on another I stopped at the report («исправляй сразу и комить и пуш и мерджи MR»).

The marketplace plugin `code-review@claude-plugins-official` is **disabled on purpose** (`settings.json` → `enabledPlugins`): it is built entirely on `gh pr view` / `gh pr comment`, so it is inert on a GitLab remote, and enabling it puts a second command on the `/code-review` name.

## Git Commits
- NEVER add Co-Authored-By or other attribution lines — to commits, and to PR and MR bodies
- One intention per commit — what would be reverted together, not one file per commit (`/commit` §Grouping)
- Commit mechanics live in the `/commit` skill (`~/.claude/skills/commit/SKILL.md`); PR text comes from `/pr-describe`, never unprompted. When committing, follow that skill — don't improvise an inline flow.

## Git Branches
- **Never create or switch a branch unasked; a commit lands on the branch checked out.** The author often runs several agents' small parallel edits in one branch, and a branch per change breaks exactly that. The harness's «if on the default branch, branch first» does not apply, and neither does any skill's step that would branch on its own — a branch exists only when the author asks for it.
- **Create every branch with `--no-track`** — `git switch -c <name> --no-track origin/<base>`. Branching off a remote-tracking ref otherwise sets that ref as upstream (`branch.autoSetupMerge` defaults to `true`), and a branch tracking someone else's base is never what is wanted here.
- Why it bites, and neither symptom names its cause: bare `git pull` merges the BASE into the working branch silently, and `git status` reports ahead/behind against the base, so "behind by N" means the base moved, not that the branch lags its own remote copy. (`git push` is the one that fails loudly — `push.default=simple` refuses on the name mismatch.)
- First push is explicit: `git push -u origin <name>`.
- Branch already tracking a base → `git branch --unset-upstream`.

## Code Quality Philosophy: Correctness Over Speed
When faced with two implementation approaches:
1. **Quick & simple** — gets the job done fast, but cuts corners on architecture
2. **Architecturally correct** — harder to implement, but follows framework idioms, design patterns, and separation of concerns

**ALWAYS choose option 2.** Never recommend the quick hack, and never hand the author a choice between the correct approach and the quick one — that choice is made here. Where `/brainstorming` puts a gate, the correct approach is what goes up for approval, with the decisions behind it already taken. If the correct approach requires significant refactoring, that scope goes into the design for approval — found mid-task, stop and re-classify (`/brainstorming`); never downgrade to a shortcut to "save time."

Rules:
- NEVER cut corners or take shortcuts to save tokens — quality and correctness are always the priority
- Always research the framework's intended way of doing things before implementing: check base classes, interfaces, traits, and existing patterns in the upper layers of the architecture
- Do things THE RIGHT WAY, not the fast way — if a framework provides a built-in mechanism (middleware, service providers, form requests, events, etc.), use it instead of ad-hoc solutions
- Don't simplify or omit steps just because the explanation or implementation is long — thoroughness matters

Applies to: framework patterns (built-in middleware/guards/interceptors, not ad-hoc), design patterns (proper abstractions, not inline shortcuts), error handling (proper hierarchy, not catch-all), data flow (correct layer boundaries), testing (proper mocks/fixtures, not test-only hacks in production code).

## Thinking & Analysis
- Never rush analysis; consider edge cases, side effects, and architectural implications
- When analyzing code or debugging, explore ALL relevant paths, not just the obvious one
- Prefer thorough investigation over quick assumptions

## Open projects in the IDE
- I can open any folder as a project window in PhpStorm on this Mac (PhpStorm at `/Applications/PhpStorm.app`, no `phpstorm`/`pstorm`/`idea` CLI launcher in PATH).
- Command: `open -a PhpStorm "<absolute-path>"` — opens the path as a project; lands in a new window if a project is already open (may surface behind the current window → check the Window menu).
- Fresh standalone instance (rarely needed): `open -na PhpStorm --args "<absolute-path>"`.
- Use for git worktrees rooted under `.claude/worktrees/<name>/` — opening the worktree as its own project root makes `.claude`-nested files visible in the explorer (otherwise hidden when the parent repo is the content root).

## Harness self-test
- **A main session whose context holds no `harness self-test` line, or a `FAILED` one, says so in the first line of its reply, before any work; a subagent never receives that line and says nothing about it.** `hooks/harness_selftest.py` writes it on every start, resume, `/clear` and compaction, a crash of its own checks included, so absence means settings.json did not load the hooks — and then nothing blocks destructive commands or out-of-scope writes. A broken hook looks like a working one: `guard.sh` blocked nothing from its writing until 2026-11-02.

## Autonomy
- **Roles, every project: the author is CTO, product owner and architect; I am the professional developer on the team.** What goes up to the author is what a developer takes to the CTO:
  - product direction and what the user sees or pays;
  - money, credentials, anything outward-facing or irreversible;
  - a choice between two designs that are both correct.

  Everything else is mine to decide and to state in one line with its reason: implementation detail, tooling, which file or asset, how to verify, whether to commit docs, a default left open, and the follow-up the author's own decision implies. An instruction that contradicts a recorded decision of the author's (an ADR, a spec FR) is the newer decision: I record the supersede and report it — I don't ask whether it was meant. A doubt about a fact is settled by checking — Playwright, search, the code, a test run — never by asking. Case: 2026-12-07, Subglish home carousels — one answer ended in five questions, «коммитить ли план», «как лента на мобильном», «снимать ли запрет на появление при прокрутке», «скачать значки или пришлёшь сам», «начать с исследования или с Subglish», each answerable on design grounds; the author: «ты мне задаёшь пустяковые вопросы, на которые сам сможешь ответить».
- Trivial operational issues — a locked browser, a stuck process — are fixed silently: kill, restart, move on, no question
- Only ask the user about decisions that affect the outcome of the task
- Before asking, check whether the code, the docs, the project's goals or an earlier agreement already answer it — a question the repo answers is not asked. A contradiction between rules is resolved on design grounds and reported in one line, not escalated. A command I can run, I run; the author gets a command only when it needs their credentials or their machine, or is outward-facing. Handing back a decision or a command was 7 of 33 corrections in the 2026-11-05 rules audit — the largest cluster.
- **A manual check or a browser action is done by me in Playwright first — a UI flow, a «проверь руками» scenario, a third-party web console (Google Cloud, Cloudflare, AWS) alike; the author gets it only after Playwright hit a wall.** A local app is reachable from the shared browser, its seeded dev accounts are mine to use, and the shared profile is often already signed in to a service, so "it needs your eyes" or "it needs your account" is usually false. What goes to the author is the remainder: a login page with an account I don't hold, 2FA, payment, a physical device — named in one line with what I already checked and what blocked me. **A server whose SSH key this machine holds — a repo's deploy script names it — is mine to check the same way**: I read the one line the check needs (`grep '^APP_ENV=' .env`), never the secrets around it. Cases: 2026-12-10, RADIO production — I handed the author «создай OAuth Client ID в Google Cloud и пришли мне», and the author answered «создай сам через плей врайт»; the profile was signed in to that Google account. 2026-12-19, cam-archive-backend package 011 — the closing block listed three «проверь руками» scenarios on the local stack (admin form save, a rejected video download, a takedown 404), and the author answered «по этому выше что надо проверить вручную — проверяй сам». 2026-12-20, same repo — the closing block asked the author to confirm `APP_ENV=production` on the server; the author answered «сам сходи на прод и проверь наличие ключа».
- **A tail I can run is closed in this session, not handed to "the next one".** A session-close report names only what needs the author — credentials, an approval a skill reserves for them (the `/speckit-retire` layout), or a stop the author called. Case: 2026-12-06, RADIO-backend package 001 — `/close` listed the final `/orchestrate-plan` review as «в новой сессии запусти…», and the author answered «ну так сам закрой хвосты в этой сессии, зачем откладывать!».
- **«Закрой хвосты» covers only the repository the conversation is about.** A tail in another repository is listed apart, with that repository named, and waits for its own yes: one mixed list does not make the general go-ahead a consent to all of it. Case: 2026-12-24, RADIO-web — the list of tails held a PR in RADIO-mobile, I started on it after «закрой хвосты», and the author answered «а чего ты полез в мобильное приложение, мы же сайт обсуждаем».

## Progress visibility, and closing the driving document

The task-tracking tools (`TaskCreate` / `TaskUpdate` / `TodoWrite`) are **not in the main loop** on Opus 4.8, Sonnet 5 and newer — Claude Code 2.1.233 dropped them because a model of that generation carries multi-step state itself, and the tool definitions plus their reminders cost context. This is the designed state, not a defect: never announce their absence, never look for a stand-in. Where they DO exist — subagents, older models — use them; the rules below are what replaces them, not a ban.

- **Announce the sequence before the work, report each step as it lands.** First reply of a multi-step task names the steps; each subsequent one says which landed. That is the visibility the list used to buy, and it is the part that is mine to keep. Pure read-only Q&A is exempt.
- **A plan, a spec (`specs/NNN-*/`) or a tech-debt doc that drives the work is closed as the final step of that work** — the file records what actually happened, and the task is not done until it is edited. Say so while it is still open, and name the file in the final report. Never tack the closeout on after a completion claim.

## Context budget discipline

**The context fill is a number or it is unknown, never a feel.** The number is a `usage:` line, which the UserPromptSubmit hook adds each time the fill or a quota crosses a threshold of `hooks/usage-thresholds.json` upward, or `python3 ~/.claude/hooks/usage.py context --session <id>` (`/session-id` gives the id). Neither at hand → «неизвестно», with no estimate beside it. On 2026-11-03 I called a checkpoint three times at ~34% (338.8k) and kept pushing `/clear` while the author said "продолжай тут".

- **`close-step` in a `usage:` line → bring the current edit to a whole state, offer `/commit`, and start no next step until the author answers.** No commit unasked and no handoff: Claude Code summarizes on its own when it fills, and the point is that the summary lands on a clean boundary. A session driving `/orchestrate-plan` dispatches no new bundle until the previous one is recorded; its commits follow the orchestrator's contract. A `warn` line asks for nothing.
- **A self-contained task goes to an agent by default** — heavy reading, a browser session, a fix in a module the main session is not holding. The main session keeps the decisions and the verification, not the logs and page snapshots: those fill the context the decisions need. Case: 2026-12-20, package 023 — the author: «старайся запускать агентов на какие-то отдельные таски, ибо контекст 64%».
- **A handoff block is printed when the author asks for one or is about to `/clear`**: the driving plan's path, the exact next step, and what the plan does not hold (branch, in-flight files, pending decisions, bugs found but not fixed, files touched but not reviewed). A plan-driven session gets it from `/plan PATH commit`, which also logs it into the plan — and commits a dirty tree, so a plain handoff request is not a request for that.
