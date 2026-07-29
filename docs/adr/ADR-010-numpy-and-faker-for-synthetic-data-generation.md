# ADR-010 — numpy and Faker for synthetic data generation

| | |
|---|---|
| Status | Accepted |
| Date | 2026-07-28 |
| Supersedes | — |
| Affects | EATP-000 |

## Context

The source-system generator (EATP-000) must sample from statistical
distributions (Poisson arrival counts, Pareto customer revenue concentration,
weighted day-of-week seasonality) and produce realistic free-text fields
(customer and supplier names, addresses) that carry the formatting
inconsistencies `docs/engineering/synthetic-data.md` requires. Neither
`polars` nor the standard library provides these. Both `numpy` and `Faker`
are absent from `docs/governance/stack.md` and `pyproject.toml`.

## Decision

Add `numpy` and `Faker` as approved dependencies, scoped to
`bramvel_platform/source_systems/`. `numpy` backs every random-variate draw
(`numpy.random.Generator`, seeded per `docs/engineering/synthetic-data.md`);
`Faker` backs free-text field generation (names, addresses, free-text notes).
Neither is used outside the generator — transformation stays in dbt/SQL per
`docs/governance/standards.md`.

## Consequences

**Positive**

- Deterministic, seedable statistical sampling via `numpy.random.Generator`
- Realistic free-text without hand-rolling name/address generators
- Faker's locale support matches Bramvel's six countries (ES, PT, FR, MX, CO, CL)

**Trade-offs**

- Two more third-party dependencies to keep current
- Faker's locale data determines the realism ceiling for addresses/names —
  acceptable since this is synthetic data, not a compliance-grade requirement

## Alternatives considered

- **Hand-rolled random sampling with `random`/`polars`** — rejected: no Pareto
  or Poisson samplers, and reimplementing them is wasted effort against a
  well-tested library.
- **`Faker` only, no `numpy`** — rejected: Faker has no statistical
  distribution support; the two libraries solve different problems.
- **Mimesis instead of Faker** — rejected: smaller locale coverage for the
  Latin American countries in scope (MX, CO, CL).
