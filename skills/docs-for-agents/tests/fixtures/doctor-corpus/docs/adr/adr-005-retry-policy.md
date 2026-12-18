# ADR-005: Retries are capped

## Status

Deprecated

## Context

Retries piled up.

## Decision

Cap retries at three.

## Consequences

- **Rejected: unbounded retries with backoff.** The queue never drains.
