---
paths:
  - "**/specs/[0-9]*/**"
  - "**/.specify/**"
---

## Spec Kit: the feature belongs to the session, not to the checkout

Scope: every `/speckit-*` command, `/plan`, `/plan-fix`, `/orchestrate-plan`, and anything else
that resolves "which `specs/NNN-<slug>/` are we on".

### The rule

`.specify/feature.json` is one slot per checkout, and Spec Kit rewrites it on every
`/speckit-specify`, `/speckit-plan` and `/speckit-tasks`. Two sessions working two packages in one
working copy therefore take the pointer from each other, and the loser plans against the winner's
package without a single error along the way.

So the current feature is **stated per session** with `/speckit-use NNN`, not read from the shared file; the `pin.sh` commands behind it are in that skill.

The pin lives in `~/.claude/speckit/session/<session_id>.json`, survives `/clear` and `/compact`,
and dies with the session.

### What enforces it

`~/.claude/hooks/speckit_feature.sh` on `PreToolUse`; its header lists every role and every
fail-open case. What changes how I act:

- A denied Edit/Write of `.specify/feature.json` is the designed path, not a failure to route around:
  `/speckit-specify` stamps that file by hand, and the denial records the value as this session's pin.
- `SPECIFY_FEATURE_DIRECTORY=… script.sh` or `gates.sh --package …` typed into the command outranks
  the pin.
- Subagents share the dispatching session's `session_id`, so an `/orchestrate-plan` implementer
  works on the same package; if that ever stops holding, the subagent sees no pin and falls back to
  `.specify/feature.json` rather than failing.
- A repo on Spec Kit < 1.0.11 ignores `SPECIFY_FEATURE_NO_PERSIST`, so its scripts still stamp the
  shared file: there `.specify/feature.json` is worth no trust, and upgrading the repo's
  `.specify/scripts/bash/` closes it.
