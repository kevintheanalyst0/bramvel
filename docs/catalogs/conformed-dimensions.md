# Conformed Dimensions and Fact Tables

**The only authoritative definition of the warehouse model.** No other file lists
dimensions. Creating anything not on this list requires an ADR.

Naming rules: `docs/engineering/naming.md`. Design rules: `docs/architecture/warehouse.md`.

---

## Conformed dimensions

Twelve. Shared by every domain.

| # | Table | Grain | SCD | Approx. rows | Notes |
|---|---|---|---|---|---|
| 1 | `dim_date` | One day | 1 | 3,653 | 2020-01-01 to 2029-12-31 |
| 2 | `dim_product` | One SKU version | 2 | 68,000 current | Category hierarchy, brand, private label flag |
| 3 | `dim_customer` | One customer version | 2 | Per scale profile | Loyalty tier, registration channel, consent flags |
| 4 | `dim_store` | One store version | 2 | 412 current | Format, opening date, selling area, country |
| 5 | `dim_warehouse` | One location version | 2 | 22 current | 8 DC + 14 regional |
| 6 | `dim_employee` | One employee version | 2 | 31,400 current | Position and grade as Type 2 attributes. EATP-001: the generated source has no `grade` field and simulates turnover, not in-tenure transfers — every employee has exactly one version |
| 7 | `dim_supplier` | One supplier version | 2 | 2,840 current | Payment terms, lead time, country. EATP-001: the generated source has no `payment_terms` or `lead_time` field — not built |
| 8 | `dim_geography` | One location | 1 | ~9,400 | Country → region → province → city → postal code. EATP-001: no source system generates below country level — built at country grain only (6 rows) until EATP-000 is extended |
| 9 | `dim_sales_channel` | One channel | 1 | 6 | Store, Web, App, Click&Collect, Marketplace, Telesales |
| 10 | `dim_promotion` | One promotion | 2 | ~4,800 | Mechanic, funding, period. EATP-001: no source system generates promotion records (only a sales_line.is_promotional flag, no promotion_id) — built with special members only, 0 real rows, until EATP-000 is extended |
| 11 | `dim_currency` | One currency | 1 | 4 | EUR, MXN, COP, CLP |
| 12 | `dim_department` | One department version | 2 | ~180 | Organisational hierarchy |

### Resolved consolidations

| Not created | Reason |
|---|---|
| `dim_position` | Position is a Type 2 attribute of `dim_employee` |
| `dim_location` | Merged into `dim_geography` |
| `dim_category` | Hierarchy lives inside `dim_product` |
| `dim_region` | Level within `dim_geography` |
| `dim_order_date` | Role-playing view over `dim_date` |

### Standard columns

Every dimension:

```text
<entity>_key        BIGINT      surrogate, PK
<entity>_id         VARCHAR     natural key from source
...attributes...
valid_from          DATE        Type 2 only
valid_to            DATE        Type 2 only, 9999-12-31 when current
is_current          BOOLEAN     Type 2 only
version_number      INTEGER     Type 2 only
is_inferred         BOOLEAN     true when created by a late-arriving fact
loaded_at           TIMESTAMP
source_system       VARCHAR
```

Special members, present in every dimension:

| Key | Meaning |
|---|---|
| `-1` | Unknown |
| `-2` | Not applicable |

---

## Fact tables

| Table | Type | Grain | Scale |
|---|---|---|---|
| `fact_sales_transaction` | Transaction | One receipt or order | Scaled |
| `fact_sales_line` | Transaction | One line of one receipt or order | Scaled |
| `fact_return_line` | Transaction | One returned line | Scaled |
| `fact_inventory_snapshot` | Periodic | One SKU, one location, one week | Scaled |
| `fact_inventory_movement` | Transaction | One stock movement | Scaled |
| `fact_purchase_order_line` | Accumulating | One PO line, updated through its lifecycle | Scaled |
| `fact_goods_receipt` | Transaction | One received line | Scaled |
| `fact_shipment` | Accumulating | One shipment leg | Scaled |
| `fact_gl_entry` | Transaction | One journal line | Scaled |
| `fact_ap_invoice` | Accumulating | One supplier invoice | Scaled |
| `fact_employee_snapshot` | Periodic | One employee, one month | Unscaled |
| `fact_service_case` | Accumulating | One customer service case | Scaled |
| `fact_promotion_coverage` | Factless | One SKU, one store, one promotion, one day | Scaled |

### `fact_sales_line` — reference definition

The most used table. Others follow the same pattern.

```text
Grain: one row per line, per transaction, per store or fulfilment location, per day.

sales_line_key           BIGINT      PK
sales_transaction_key    BIGINT      FK
date_key                 INTEGER     FK  yyyymmdd
product_key              BIGINT      FK
customer_key             BIGINT      FK  -1 when unidentified
store_key                BIGINT      FK  -2 for pure e-commerce
warehouse_key            BIGINT      FK  -2 for in-store
employee_key             BIGINT      FK  -2 for e-commerce
geography_key            BIGINT      FK
sales_channel_key        BIGINT      FK
promotion_key            BIGINT      FK  -2 when not promoted
currency_key             BIGINT      FK
transaction_number       VARCHAR     degenerate dimension
line_number              INTEGER     degenerate dimension

sold_quantity            DECIMAL(12,3)   additive
gross_sales_amount_local DECIMAL(14,2)   additive
discount_amount_local    DECIMAL(14,2)   additive
net_sales_amount_local   DECIMAL(14,2)   additive
tax_amount_local         DECIMAL(14,2)   additive
cost_amount_local        DECIMAL(14,2)   additive
gross_sales_amount_eur   DECIMAL(14,2)   additive
discount_amount_eur      DECIMAL(14,2)   additive
net_sales_amount_eur     DECIMAL(14,2)   additive
tax_amount_eur           DECIMAL(14,2)   additive
cost_amount_eur          DECIMAL(14,2)   additive

loaded_at, source_system, batch_id
```

**No ratio is stored.** `margin_percent` and every other ratio is computed in the
semantic layer from additive components. See `docs/catalogs/kpi-catalog.md`.

### Relationship to the identity

```text
net_sales_amount = gross_sales_amount - discount_amount
gross_profit     = net_sales_amount   - cost_amount
```

These must hold to the cent in every layer. Enforced by a reconciliation test.
