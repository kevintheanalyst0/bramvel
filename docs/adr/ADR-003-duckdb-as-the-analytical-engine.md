# ADR-003 — DuckDB as the analytical engine

| | |
|---|---|
| Status | Accepted |
| Date | 2026-07-28 |
| Supersedes | — |
| Affects | All warehouse, BI and analytics projects |

## Context

The platform runs on a single developer machine under WSL2. At the `dev` scale profile the warehouse holds roughly 28 million rows. Analytical workloads are read-heavy aggregations over star schemas with a single concurrent user.

## Decision

DuckDB is the analytical engine for `raw`, `stg`, `core` and `mart_*`. PostgreSQL is used where genuine concurrency is required: the semantic layer API, AI services and Power BI DirectQuery, served from `bramvel_serve`.

## Consequences

**Positive**

- Columnar execution makes aggregations over 28M rows sub-second
- Zero operational overhead — a single file, no server
- Reads Parquet directly, so `raw` needs no load step
- Runs in CI with no infrastructure

**Trade-offs**

- Single-writer. Concurrent writes are not possible
- The warehouse file is not a shareable service, so a serving layer is required
- Less familiar to reviewers than PostgreSQL

## Alternatives considered

- **PostgreSQL for everything** — rejected: row-store aggregation over the fact tables is an order of magnitude slower, and the operational overhead buys nothing for a single user.
- **Cloud warehouse (Snowflake, BigQuery)** — rejected: recurring cost with no analytical benefit at this volume.
- **Spark** — rejected: 28 million rows does not justify a distributed engine.
