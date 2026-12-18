# ADR-001: Session scope lives in the request

> **Superseded by:** ADR-003

- **Related:** docs/specs/auth.md

## Context

Sessions leaked between tenants.

## Decision

Bind the session scope to the request object.

## Consequences

- **Rejected: a global scope singleton.** It leaks across queue jobs.
