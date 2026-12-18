# A working Claude Code configuration, published to read

This is the `~/.claude` directory of Ruslan Novikov as it runs day to day: global rules, skills, subagent definitions, hooks, and the decision records behind them. It is a read-only example. Nothing here is packaged for installation.

## Take parts, not the whole

Read it, then copy the piece you need:

- `CLAUDE.md`, `rules/` — global instructions: response style, epistemic rules, tool discipline, density.
- `skills/` — one directory per skill: `SKILL.md`, the scripts it calls and their tests. `seo`, `review2`, `landing`, `orchestrate-plan`, `docs-for-agents` and the `speckit-*` set are the larger ones.
- `agents/` — the subagent definitions (`implementer`, `reviewer`, `verifier`) that `orchestrate-plan` dispatches.
- `hooks/` — Claude Code hooks: a guard against destructive shell commands, a write-scope check, a self-test of the harness, a usage line. Most have a shell test in `hooks/tests/`.
- `githooks/` — git hooks of this repository and the leak scanner behind them.
- `docs/adr/` — decisions, each with the alternatives it rejected. `docs/techdebt/` holds open debt; `docs/subagent-routing.md` maps review and orchestration stages to agents, models and effort.
- `specs/RETIRED.md` — the journal of finished Spec Kit packages. `.specify/` is the installed Spec Kit.
- `vendor/` — third-party copies with their own notices.

## Why not clone it into your own `~/.claude`

- **Absolute paths.** `settings.json`, hooks and skill texts name the author's home directory. Portability to another machine is out of scope.
- **Missing private files.** `rules/private.md`, the private skills and an MCP server are symlinks into `private/`, a separate private repository. A clone has none of them, and a few public files point at them.
- **Keys.** Secrets live in `~/.claude/.env`, which no git repository holds; `.env.example` lists the key names. Skills that need a key refuse to run without it.
- **Git hooks.** `githooks/` runs `gitleaks` and a scanner that reads a private list of names, so a clone checks secrets only. Wiring them takes `git config core.hooksPath githooks` and `brew install gitleaks`.

## Names in examples

Cases recorded in rules and ADRs name projects by aliases (`work-backend`, `work-frontend`) and third-party sites by reserved domains (`example.com`). The aliases stand for the author's work projects; the real names are not published.

## History

This repository starts from one root commit that holds the tree at the moment of publication; find it with `git rev-list --max-parents=0 HEAD`. Commit hashes cited by ADRs, tech-debt entries and `specs/RETIRED.md` that predate it point into a private history that is not published, so `git show <hash>` fails in a clone. Each document carries the substance of its decision; the hash is only the evidence. The author reads the earlier history through a private remote. The decision: [ADR-064](docs/adr/adr-064-public-release-from-one-root-commit-history-in-private-archive.md).

## License

MIT, see [LICENSE](LICENSE). Copies under `vendor/` keep their own notices.
