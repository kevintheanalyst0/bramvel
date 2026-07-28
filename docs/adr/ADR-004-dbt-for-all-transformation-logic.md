# ADR-004 — dbt for all transformation logic

| | |
|---|---|
| Status | Accepted |
| Date | 2026-07-28 |
| Supersedes | — |
| Affects | All warehouse and mart projects |

## Context

Twenty-six projects will write transformation logic against a shared warehouse over a long period. Logic must be version-controlled, testable, documented and traceable, and later projects must be able to see what earlier ones built.

## Decision

All transformation from `stg` upward is dbt. Python handles extraction and generation only. Data quality tests are dbt tests, not a separate framework.

## Consequences

**Positive**

- Lineage is derived automatically from `ref()`, which delivers most of EATP-007
- Tests live beside the models they protect
- Documentation is generated from the same source
- Incremental materialisation is declarative

**Trade-offs**

- Everything must be expressible in SQL; complex procedural logic is awkward
- Adds a build step and a dependency
- Jinja templating has a learning curve

## Alternatives considered

- **Python and pandas pipelines** — rejected: no lineage, no free testing, no documentation, and memory pressure at fact-table scale.
- **Raw SQL scripts with a runner** — rejected: dependency ordering and testing would have to be built by hand.
- **SQLMesh** — reasonable, but dbt's ecosystem and familiarity to reviewers matter for a portfolio.
