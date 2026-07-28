# ADR-002 — Use snake_case for all identifiers

| | |
|---|---|
| Status | Accepted |
| Date | 2026-07-28 |
| Supersedes | Prior PascalCase convention (`FactSales`, `DimProduct`) |
| Affects | Every SQL, dbt and Python artefact |

## Context

The previous convention used PascalCase for database objects. PostgreSQL folds unquoted identifiers to lowercase, so `FactSales` silently becomes `factsales`. Preserving PascalCase requires double-quoting every identifier in every query, permanently, and any missed quote is a runtime error. DuckDB and dbt both default to lowercase.

## Decision

All database identifiers use `snake_case`: `fact_sales_line`, `dim_product`, `net_sales_amount_eur`. Python follows PEP 8. Full rules in `docs/engineering/naming.md`.

## Consequences

**Positive**

- No quoting required anywhere
- Identical identifiers across PostgreSQL, DuckDB, dbt and Python
- Eliminates an entire class of silent bugs
- Matches the dominant convention in the modern data stack

**Trade-offs**

- Diverges from the PascalCase style common in older Microsoft BI documentation
- Power BI display names must be set separately, since `net_sales_amount_eur` is not presentation-ready

## Alternatives considered

- **PascalCase with universal quoting** — rejected: permanent friction and a guaranteed source of production errors.
- **PascalCase in Power BI, snake_case in the warehouse** — rejected: two naming worlds means a translation layer and constant ambiguity about which name is authoritative.
