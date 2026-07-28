# ADR-005 — Fix the conformed dimension set at twelve

| | |
|---|---|
| Status | Accepted |
| Date | 2026-07-28 |
| Supersedes | Earlier lists of 6, 8 and 10 dimensions across three documents |
| Affects | Every project touching the warehouse |

## Context

The previous repository defined conformed dimensions in three files with three different lists — six, eight and ten. Domains independently introduced `dim_position`, `dim_location` and `dim_department`, which is exactly the fragmentation conformed dimensions exist to prevent.

## Decision

Twelve conformed dimensions, defined once in `docs/catalogs/conformed-dimensions.md` and listed nowhere else: date, product, customer, store, warehouse, employee, supplier, geography, sales_channel, promotion, currency, department. `dim_position` becomes a Type 2 attribute of `dim_employee`. `dim_location` merges into `dim_geography`. Creating a thirteenth requires a new ADR.

## Consequences

**Positive**

- One list, one file, no drift possible
- Every domain integrates by construction
- Dimension proliferation requires a deliberate, recorded decision

**Trade-offs**

- A genuinely new dimension costs an ADR, which is intentional friction
- `dim_geography` carries mixed granularity, from country down to postal code

## Alternatives considered

- **Let each domain define what it needs** — rejected: this is what produced the fragmentation being fixed.
- **A minimal core of six with domain extensions** — rejected: the boundary between core and extension becomes the new argument.
