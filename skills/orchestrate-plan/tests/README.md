# orchestrate-plan tests

## Contract check (runnable)

```bash
bash ~/.claude/skills/review2/scripts/check-contract.sh
```

Greps fixed literals; exit 1 names the missing one. What it guards:

- the `/review2` report contract R2 parses («Сводная таблица», «Критические проблемы», `Нет изменений для review`, `Отчёт:`, `Сборка отчёта отклонена:`, the `[security]` label) and the R1/R2 branches built on it (`prev`, `REVIEW_RENDER_FAILED`, `SECURITY_FINDING`);
- the subagent-routing contract: the agents' frontmatter, the citation of `docs/subagent-routing.md` in every dispatching skill, orchestrate-plan's tier, dispatch-record and fallback-trigger lines;
- the plan-execution literals shared by `plan/SKILL.md`, `orchestrate-plan/SKILL.md`, `references/plan-format.md` and `scripts/run_state.py` — `packed-for`, the `run_state.py pack` call, `**Completed steps:**`, `UNION ALLOWED PATHS` — and the envelope fields the implementer and the verifier return to `orchestrate-plan/SKILL.md` (`test_full_scope`, `head_test_full`, `claims`).

## run_state.py (runnable)

```bash
cd ~/.claude/skills/orchestrate-plan && /usr/bin/python3 -m unittest tests.test_run_state
```

Drives the script over throwaway git repositories, no model involved: which steps are done, drift, `next_action` order, and the state left behind by each stop. `Weighing` and `Packing` cover `pack` over plan files alone: what makes a step Heavy, Medium or Light, a new map, a repack for another window, the two overrides, a map left as it is.

## span.py (runnable)

```bash
cd ~/.claude/skills/orchestrate-plan && /usr/bin/python3 -m unittest tests.test_span
```

Pins the Session Map `done` span: local time under a fixed `TZ`, the end dated only across a local midnight, hours not wrapped past a day.

## fixtures/smoke-plan.md

Minimal 3-step plan (`add`, `multiply`, `history table`); every step fits one TDD cycle.

Step 1.3 carries no `tier` key and its body names a schema migration, so the tier heuristic (`~/.claude/docs/subagent-routing.md`) resolves it to `strong`. The fixture ships a hand-written `## Session Map` with no `packed-for` marker (S1 = 1.1, 1.2; S2 = 1.3), which B5 takes as-is; `pack` on its own would put three tiny steps into one bundle and no bundle would run on the standard tier.

## Smoke run (manual)

Not automated: it needs a sandbox Python repo with ruff, pyright and pytest.

```bash
mkdir /tmp/orch-smoke && cd /tmp/orch-smoke
git init && python -m venv .venv && source .venv/bin/activate
pip install ruff pyright pytest
mkdir docs && cp ~/.claude/skills/orchestrate-plan/tests/fixtures/smoke-plan.md docs/
git add -A && git commit -m "chore: smoke fixture"
# In Claude Code: /orchestrate-plan /tmp/orch-smoke/docs/smoke-plan.md
```

Expected after completion:

- `~/.claude/orchestrate-plan/state/<md5 of the plan path>/orchestrator.json` shows `status=done`, and `run_state.py status` lists 1.1, 1.2 and 1.3 under `done`.
- `git log --oneline` has exactly one commit per step carrying `[plan: 1.1]`, `[plan: 1.2]`, `[plan: 1.3]`, plus the orchestrator's own `chore(orchestrator): … [plan: orchestrator]` records and any `fix(<scope>): … [plan: review]` commit.
- `bundle_started: S1 … tier=standard` and `bundle_started: S2 … tier=strong (1.3: migration)` — «schema migration» matches two keywords, and `migration` comes first in the list that owns the order.
- The Progress Log carries one dispatch record per dispatch: `kind=bundle agent=implementer tier=standard` for S1 with `model=` the id the `sonnet` alias resolves to that day, `tier=strong` for S2 with the id of the `opus` alias, `kind=spec-verify agent=verifier` after each.
- `/review2` on the run's range returns 0 findings, or one review iteration fixes them.
