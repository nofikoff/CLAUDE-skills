---
paths:
  - "**/specs/[0-9]*/**"
  - "**/docs/plans/**"
---

## Plan scope: `allowed_paths` is the source root

Scope: every plan or task document that declares write scope per step — Spec Kit's `specs/NNN-*/tasks.md` once `/plan-fix` has made it orchestrate-ready, orchestration plans in `docs/plans/`, any hand-written step list carrying `plan-meta`. Binds the commands that write `plan-meta` (`/plan-fix`, and `/plan` when it proposes it) and me whenever I author steps myself. `/speckit-tasks` and `/speckit-plan` are outside it: neither emits `plan-meta`, and adding it at that stage is the mistake, not the rule.

### The rule

`plan-meta.allowed_paths` names the repo's **source root** — `src/**` where the code lives under `src/`, otherwise whatever that repo calls it (`app/**`, `lib/**`, `packages/**`), plus the doc trees a closeout step genuinely writes (`docs/**`, `CLAUDE.md`). Never an enumeration of the subtrees one step expects to touch.

Steps that write only documentation keep their narrow list — a closeout step has no business in `src/`, and that boundary costs nothing because it is never wrong.

Why, with the measurement, the signature case and the rejected alternatives: [ADR-033](../docs/adr/adr-033-plan-scope-allowed-paths-source-root.md). What a step means to touch is a declaration of intent, and it belongs in the step's prose and its `Done when`, where a verify pass checks a commit against it.

### When to narrow anyway

Only where something real is at stake: bundles running concurrently against one worktree, an agent type I would not hand the tree to, or a step whose whole point is that it must not touch a neighbouring module. Sequential bundles — the normal case — do not qualify.
