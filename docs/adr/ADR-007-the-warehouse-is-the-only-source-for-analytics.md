# ADR-007 — The warehouse is the only source for analytics

| | |
|---|---|
| Status | Accepted |
| Date | 2026-07-28 |
| Supersedes | — |
| Affects | All BI, analytics and AI projects |

## Context

Analytical consumers could read from operational systems, from raw extracts, or from the warehouse. Allowing more than one path produces the fragmentation the programme exists to eliminate.

## Decision

Every dashboard, model, API and AI service reads from `core` or `mart_*`. Reading `raw`, `stg` or a source system directly is prohibited. Exploratory notebooks may read `raw` for profiling but never produce a deliverable from it.

## Consequences

**Positive**

- A metric returns the same value regardless of who asks
- Source changes are absorbed in one place
- Access control has one surface

**Trade-offs**

- Anything not yet in the warehouse blocks the consumer until it is modelled
- Adds latency between a source change and its availability

## Alternatives considered

- **Direct query against operational systems for real-time needs** — rejected: no history, no conformance, and load on transactional systems.
- **A permitted exception process** — rejected: exceptions become the norm.
