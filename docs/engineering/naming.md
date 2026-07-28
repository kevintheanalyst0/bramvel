# Naming Conventions

Binding. Every identifier in the repository follows these rules.

Decision record: `docs/adr/ADR-002-snake-case-identifiers.md`.

---

## Why snake_case

PostgreSQL folds unquoted identifiers to lowercase. `FactSales` becomes `factsales`
unless every reference is double-quoted, forever. `snake_case` avoids the problem
entirely and matches Python, dbt and DuckDB conventions.

---

## Database

| Object | Rule | Example |
|---|---|---|
| Schema | Lowercase, purpose-prefixed | `raw`, `stg`, `core`, `mart_sales` |
| Dimension table | `dim_<singular entity>` | `dim_product`, `dim_customer` |
| Fact table | `fact_<business process>` | `fact_sales_line`, `fact_gl_entry` |
| Bridge table | `bridge_<a>_<b>` | `bridge_product_category` |
| Staging model | `stg_<source>__<entity>` | `stg_pos__transactions` |
| Mart model | `<domain>_<subject>` | `sales_daily_by_store` |
| Surrogate key | `<entity>_key` | `product_key`, `store_key` |
| Natural key | `<entity>_id` | `product_id`, `store_id` |
| Date foreign key | `<role>_date_key` | `order_date_key`, `delivery_date_key` |
| Boolean | `is_` or `has_` prefix | `is_current`, `has_promotion` |
| Amount | `<measure>_amount` | `net_sales_amount` |
| Quantity | `<measure>_quantity` | `sold_quantity` |
| Currency variants | `_local` / `_eur` suffix | `net_sales_amount_eur` |
| Audit columns | Fixed names | `loaded_at`, `source_system`, `batch_id` |

## Role-playing dimensions

When one dimension is used twice in a fact, prefix the role, not the dimension:

```text
order_date_key   → dim_date
ship_date_key    → dim_date
```

Never create `dim_order_date`.

## Python

| Object | Rule |
|---|---|
| Module, function, variable | `snake_case` |
| Class | `PascalCase` |
| Constant | `UPPER_SNAKE_CASE` |
| Private | Leading underscore |
| Package | `snake_case`, no hyphens |

## Files

| Type | Rule | Example |
|---|---|---|
| Documentation | `kebab-case.md` | `data-quality.md` |
| SQL and dbt models | `snake_case.sql` | `fact_sales_line.sql` |
| Python | `snake_case.py` | `generate_sales.py` |
| Power BI | `PascalCase.pbix` | `SalesIntelligence.pbix` |
| Notebooks | `NN-kebab-case.ipynb` | `01-explore-seasonality.ipynb` |

## API

Plural lowercase nouns, kebab-case for multi-word:

```text
GET /api/v1/metrics/net-sales
GET /api/v1/dimensions/products
```

## Forbidden

- Abbreviations that are not in `docs/catalogs/glossary.md`
- Spanish in any identifier
- Reserved words as column names (`order`, `group`, `user`)
- Table-name prefixes that repeat the schema (`core.core_dim_product`)
