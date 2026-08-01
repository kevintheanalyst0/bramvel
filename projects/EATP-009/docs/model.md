# EATP-009 — Model and design notes

## Architecture

Same pattern as EATP-008 (`docs/adr/ADR-008-the-semantic-layer-owns-metric-
definitions.md`, `docs/adr/ADR-015-replace-powerbi-with-echarts.md`): a
FastAPI app serving an Apache ECharts frontend. Every KPI and every
dimensional cut that the semantic layer can already produce
(`on_hand_units`, `inventory_value`, `inventory_turnover`,
`days_of_inventory`, `stockout_rate_pct`, `in_stock_rate_pct`,
`excess_inventory_value`, `shrinkage_pct`) is called through
`bramvel_platform.semantic.engine.resolver.resolve()` — never
reimplemented. All ten Inventory metrics in `docs/catalogs/kpi-catalog.md`
were already registered and implemented in
`bramvel_platform/semantic/registry/inventory.yaml` /
`bramvel_platform/semantic/engine/computed.py` before this project started
(built under EATP-002/003); EATP-009 added no new metric.

### Why this app also reads `mart_inventory` directly

Three views need row-level detail the semantic layer's grouped-aggregate
API cannot produce: a category × country intensity grid, a days-of-supply
histogram, and a ranked list of specific excess SKU-locations. `resolve()`
only returns aggregated group-by rows for a metric, never per-row
attributes like `days_of_supply` or `abc_class`. Per
`docs/architecture/platform.md`, `mart_<domain>` exists precisely for
"domain-specific aggregates and wide tables for BI" and consumption is
allowed to read it directly (only `raw`/`stg` are off-limits). Every such
query in `app/main.py` is a plain read of columns the mart already computed
— no formula is reimplemented here either.

## `mart_inventory` — three tables

| Table | Grain | Purpose |
|---|---|---|
| `inventory_weekly_position_by_sku_location` | SKU, location, week (= `fact_inventory_snapshot`'s own grain) | Adds `days_of_supply`, `is_excess`, `is_stockout` |
| `inventory_movement_weekly_by_location` | week-ending Sunday, location, movement type | Rolled up from `fact_inventory_movement` for network/location trend charts |
| `inventory_abc_classification_by_sku` | current SKU | ABC classification by full-history Net Sales |

`on_hand_quantity` / `on_hand_value_eur` are carried through **unchanged**
from `fact_inventory_snapshot` — never re-aggregated across `date_key` —
so the semi-additivity rule (`docs/architecture/warehouse.md`) holds
trivially and the mart reconciles to `core` exactly (see reconciliation
tests below).

### `days_of_supply` / `is_excess`

Reuses, to the calendar day, the exact definition already implemented in
`bramvel_platform/semantic/engine/computed.py::excess_inventory_value`:
latest `on_hand_quantity` / average daily units sold over the trailing 90
calendar days, joined on product + store.

**Bug found and fixed during Phase 4 validation**: the first version joined
sales on `product_key, store_key` without excluding `store_key = -2`.
`fact_inventory_snapshot` uses `store_key = -2` to mean "this row is a
warehouse, not a store" (per that fact's own location-resolution logic),
but `fact_sales_line` uses `store_key = -2` to mean "pure e-commerce, no
physical store" (per `docs/catalogs/conformed-dimensions.md`'s reference
`fact_sales_line` definition) — the two facts reuse the same special-member
key for unrelated meanings. Unfiltered, every warehouse snapshot row
matched against network-wide e-commerce demand for that product, producing
nonsense `days_of_supply` in the tens of thousands. Fixed by restricting
the sales side of the join to `store_key > 0` (real stores only), so
warehouse rows correctly resolve to `NULL` `days_of_supply` and are never
flagged excess — warehouses don't sell, per `docs/domains/inventory.md`.
Caught by inspecting the rendered "Top slow movers" table during visual
verification (every row showed location "Not Applicable" and days-of-supply
in the hundreds of thousands), not by a dbt test — none of the schema tests
constrain the *value* of `days_of_supply`, only its nullability and type.

### ABC classification

Not in `docs/catalogs/kpi-catalog.md` or `docs/catalogs/glossary.md` — an
EATP-009 design decision, made per project rule 3 (decide technical
questions, don't ask Kevin). Uses the standard Pareto convention: rank
every current SKU (`dim_product.is_current`) by full-history Net Sales
descending, classify by cumulative revenue share — A up to 80%, B up to
95%, C the remainder, including SKUs with zero recorded sales (they sort
last, landing in C). Covers all 90,570 current SKUs in the actual built
`dim_product` table — not the ~68,000 in `docs/business/parameters.md`'s
narrative figure, which (like several other counts documented in that
file's "Data history" section) undershoots the generator's real output.

**The resulting split is much flatter than a typical real-world Pareto
curve**: 41,856 SKUs (46%) fall in class A, not the ~20% a real retailer
would see. Checked and confirmed not a classification bug — the synthetic
sales generator distributes revenue near-uniformly across SKUs (top SKU is
only 0.006% of total Net Sales) rather than modelling realistic long-tail
concentration. A synthetic-data characteristic inherited from EATP-000, out
of scope to fix here.

### `inventory_movement_weekly_by_location`

Deliberately excludes `product_key` from the grain: this table is for
network/location-level movement trends (receipts vs. sales vs. shrink
volume over time), the level `docs/governance/visualization-guide.md`'s
inventory heatmap and shrinkage views need. Any product-level cut of a
movement metric (e.g. shrinkage by category) goes through the semantic
layer's `shrinkage_pct` metric directly.

## Reconciliation

Two singular dbt tests (`bramvel_platform/transform/tests/
reconcile_mart_inventory_*.sql`), same pattern as EATP-008's:

- `reconcile_mart_inventory_weekly_position_vs_core` — total
  `on_hand_value_eur` and row count across the whole mart must match
  `fact_inventory_snapshot` exactly (they're the same rows, unchanged).
  **Measured: exact match, €0.00 variance, both at total history and at
  the latest snapshot alone (€2,202,007,696.71).**
- `reconcile_mart_inventory_movement_vs_core` — total `movement_value_eur`
  must match `fact_inventory_movement`. **Measured: exact match.**

## Known data limitations (out of scope for EATP-009)

Both found during Phase 4 validation, both inherited from the EATP-000
generator / EATP-001 warehouse build (already `Done`, not owned by this
project) — documented rather than silently worked around, same posture as
EATP-008's Average Ticket defect (`projects/EATP-008/README.md`
Limitations).

1. **Stockout rate is ~38–40%, not the 3.1% generator parameter** — see
   README's acceptance-criteria section for the full account.
2. **Standing inventory is wildly disproportionate to sales velocity**: at
   the latest snapshot, on-hand units (~49.5M) are ~24× the FY2025 units
   sold (~2.07M), i.e. the same units-vs-value scale mismatch that produced
   EATP-008's inflated Average Ticket, expressed here as `Inventory
   Turnover` computing to 0.04× instead of the documented 9.2×/year, and
   `Days of Inventory` to ~8,962 instead of ~40. Verified this is a `core`
   characteristic, not a mart bug, by reconciling the mart's total
   inventory value to `fact_inventory_snapshot` exactly (see above) and by
   independently summing FY2025 `cost_amount_eur` from `fact_sales_line`.
   `Inventory Turnover` and `Days of Inventory` are still reported (per the
   charter, and because the formula itself is correct and already
   implemented in the semantic layer) — the dashboard's numbers are simply
   not the ones a reader should expect from the business narrative.
3. **`days_of_supply` is sparse at `dev` scale**: at the latest snapshot,
   ~98% of on-hand inventory value has no matching sales in its trailing
   90-day window (`avg_daily_units_sold_90d IS NULL`), so `is_excess`
   evaluates to false for it by construction, not because it's genuinely
   healthy stock. `docs/business/parameters.md`'s scaling rule keeps
   dimension cardinality (68,000+ SKUs, 412 stores) fixed across scale
   profiles while scaling fact volume down by 0.001 at `dev` — so most
   SKU-store combinations simply have zero sales in any given 90-day
   window at this profile. The Excess & Slow Movers report is directionally
   correct (the SKU-locations it does flag are genuinely excess) but
   under-counts at `dev` scale; it would be far more complete at `demo` or
   `full` scale, neither of which is available in this environment.
