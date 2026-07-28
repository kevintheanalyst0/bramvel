# ADR-006 — Synthetic data with documented scale profiles

| | |
|---|---|
| Status | Accepted |
| Date | 2026-07-28 |
| Supersedes | — |
| Affects | All projects |

## Context

Bramvel is fictional, so all data is generated. The business narrative describes EUR 8.4 B of revenue and over a billion sales lines per year, which cannot be generated or queried on a single machine. Twenty-six projects must nonetheless work on identical, reproducible data.

## Decision

One deterministic generator produces source-system-shaped data from a fixed master seed. Volumes scale by a documented profile — `test`, `dev`, `demo`, `full` — applied to fact rows and customers only; all other dimensions keep full cardinality. `dev` is the default. Standards in `docs/engineering/synthetic-data.md`.

## Consequences

**Positive**

- Every project works on byte-identical data, so results are comparable
- Data is reproducible from a seed and never committed
- Dimensional analysis stays realistic because 412 stores and 68,000 SKUs are always present
- The generator deliberately injects defects, giving the quality and MDM projects real work

**Trade-offs**

- Reported figures at `dev` scale are not the narrative figures and must always be labelled
- Changing the generator invalidates completed projects
- The generator is itself a substantial piece of software to maintain

## Alternatives considered

- **A public dataset such as Adventure Works or Contoso** — rejected: fixed schema, no control over defects, and no coherent multi-country omnichannel story.
- **Generating at full narrative scale** — rejected: over a billion rows per year is not queryable on the target machine.
- **Per-project ad-hoc data** — rejected: projects could not integrate, which defeats the platform premise.
