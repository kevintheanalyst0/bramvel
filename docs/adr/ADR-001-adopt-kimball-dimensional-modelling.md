# ADR-001 — Adopt Kimball dimensional modelling

| | |
|---|---|
| Status | Accepted |
| Date | 2026-07-28 |
| Supersedes | — |
| Affects | All warehouse and BI projects |

## Context

The platform must serve business intelligence, self-service analytics and machine learning from one model. The audience is business-facing and the delivery model is incremental — one domain at a time, over 26 projects.

## Decision

The warehouse uses Kimball dimensional modelling: star schemas, conformed dimensions, surrogate keys and slowly changing dimensions. Design rules live in `docs/architecture/warehouse.md`.

## Consequences

**Positive**

- Business users can navigate the model without training
- Each domain can be delivered independently while integrating through conformed dimensions
- Star schemas perform well in both DuckDB and PostgreSQL
- Power BI's model is natively dimensional

**Trade-offs**

- ETL is more complex than a normalised load, particularly for Type 2 history
- Grain must be decided correctly up front; changing it later means a new table
- Conformed dimensions require governance or they drift apart

## Alternatives considered

- **Inmon 3NF then marts** — rejected: two models to maintain and a longer path to first delivery, which does not suit incremental project-by-project work.
- **Data Vault** — rejected: optimised for auditability and source volatility. Sources here are simulated and stable, and the extra modelling layer would slow every downstream project.
- **One Big Table per domain** — rejected: no conformed integration, so cross-domain analysis becomes impossible.
