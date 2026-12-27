# ~/.claude — repository map

Project memory of this repository: it loads only when a session runs inside `~/.claude`. The root `CLAUDE.md` is the global file every repository loads, so nothing about these documents goes there.

**This repository is public since 2026-12-18** (`origin` = github.com/nofikoff/CLAUDE-skills, history from one root commit; the older history is the private remote `archive`). Every committed line is world-readable. A new client, employer project, host or person goes into `private/denylist.tsv` before it is written into any tracked file: the hooks refuse only names already on that list (plus secret shapes and real key values), and `githooks/README.md` §Limits names the git paths that skip them. Text that tells what the old history holds — which secret sat there, which file carried a real name — is a leak of its own: it never goes into a tracked file.

## What to open when you touch what

A document missing from this list does not exist for an agent: a new `docs/specs/*.md` is created together with its line here, or not at all.

- Changing a stage's agent, model or effort in `/orchestrate-plan`, `/review2`, `/review2-full` → `docs/subagent-routing.md`. `/orchestrate-plan` reads its §Tier heuristic by name at bootstrap, so moving or renaming that section changes how every untagged step is tiered.
- Before changing review roles or routing → `docs/adr/`. Already rejected: an LLM planner per run (ADR-002), Haiku as a review tier (ADR-003), five roles over 8-file shards instead of 12 finders (ADR-001).
- Known debt in the skills → `docs/techdebt/README.md`; a new item is filed together with its line there.
- Touching the leak scanner or its hooks (`githooks/`, `.gitleaks.toml`) → `githooks/README.md`, the scanner's contract; what the hooks do not see is its §Limits. Moving a file into or out of the private part (`private/` and the symlinks into it) → ADR-065; why the public history starts at one root commit and the old one is a private archive → ADR-064.
- Search Console access of `/seo core` (`gsc_fetch.py`) runs on a personal OAuth client; its document is private → `rules/private.md`.
- Auditing the global rules themselves (`CLAUDE.md`, `rules/*.md`) for staleness, duplicates and conflicts with the harness → `docs/plans/2026-11-05-rules-audit-methodology.md`; steps 1–3 done 2026-11-05, fixes 2026-11-06, step 3 rerun 2026-12-27; findings, what is left and data paths in its §Progress.
- A `rules/*.md` with `paths:` frontmatter is absent from context until a matching file is opened. So a rule that governs a decision taken before that needs its ban or a "Read it before …" line in the root `CLAUDE.md`.
- Terminology hook (`hooks/terminology_scan.py`, Stop + UserPromptSubmit + PostToolUse) holds the scan patterns for the listed banned forms (the open test stays in `rules/response-style.md` §Terminology; a new form goes into the hook first). `docs/_local/rules-audit/scripts/scan_assistant.py` imports those patterns, so the before/after numbers and the hook cannot drift. Its log `~/.claude/terminology-scan/log.jsonl` is the before/after measurement of the audit's Step 4 — filter out `cwd` under `~/.claude` and non-interactive `permission_mode` before comparing.
- Touching the status line wrapper (`statusline-command.sh`), `hooks/usage.py`, `hooks/usage_line.py`, `hooks/usage-thresholds.json` or the quota check of `/orchestrate-plan` §L2/§R3 → `docs/specs/usage-thresholds.md`: the snapshot allow-list (no paths, no account identity) and the byte-for-byte status line break silently. Already rejected: transcript length as the context source and payload `rate_limits` as the stop basis (ADR-036), a freshness cut on exhausted windows (ADR-037), handoff or commit on a threshold (ADR-038).
- A check that comes out green while checking the wrong thing here (configured effort is `modelSettings` first, for one) → `docs/specs/agent-traps.md`; a new trap is one entry there.
- Changing `mcp/duet-mailbox/` or the protocol between its hook and the mailbox → `mcp/duet-mailbox/README.md` and `specs/023-duet-mailbox/contracts/`: `hook.py` runs on the system Python 3.9 in every session, and a waiter started before a change keeps the old protocol for up to a day.
- Documentation contract (knowledge classes, ADR, techdebt, the `docs/_local/` split) → `skills/docs-for-agents/SKILL.md`; not restated here.
