# ADR-003: One auth pipeline

> **Supersedes:** ADR-001 · ADR-002 (partial) — token refresh only

## Context

Two pipelines disagreed on scope; ADR-001 is replaced here.

## Decision

Run every request through one auth pipeline.

## Consequences

- **Rejected: keep both pipelines behind a flag.** The flag never gets removed.
