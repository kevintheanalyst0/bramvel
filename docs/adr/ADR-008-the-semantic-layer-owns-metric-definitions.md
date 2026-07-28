# ADR-008 — The semantic layer owns metric definitions

| | |
|---|---|
| Status | Accepted |
| Date | 2026-07-28 |
| Supersedes | — |
| Affects | EATP-002 and every consuming project |

## Context

Eight BI and analytics projects will compute the same metrics. If each implements its own formula, Power BI, a Python model and an AI copilot will return different numbers for Gross Margin, which is the exact failure the programme is meant to eliminate.

## Decision

Metric definitions live in `docs/catalogs/kpi-catalog.md` and are implemented once in the semantic layer built by EATP-002. Consumers call the semantic layer or the mart it materialises. No consumer reimplements a formula.

## Consequences

**Positive**

- One number per metric across every surface
- A definition change propagates everywhere at once
- Natural language analytics and AI copilots have a governed interface to query

**Trade-offs**

- EATP-002 becomes a hard dependency for most of the portfolio
- The semantic layer must cover a metric before a consumer can use it
- Power BI still needs its own measure definitions, which must be generated from the catalog rather than hand-written

## Alternatives considered

- **Metrics defined in Power BI only** — rejected: Python models and AI services cannot reach them.
- **Metrics as mart columns** — rejected: ratios are non-additive and break on aggregation.
- **Each project defines its own** — rejected: this is the problem.
