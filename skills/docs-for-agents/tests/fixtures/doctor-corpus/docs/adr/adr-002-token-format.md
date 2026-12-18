# ADR-002: Tokens are opaque

> **Superseded by:** ADR-003 (partial)

## Context

Clients parsed token internals.

## Decision

Issue opaque tokens and keep claims server-side.

## Consequences

- **Rejected: JWT with public claims.** Clients start depending on the claims.
