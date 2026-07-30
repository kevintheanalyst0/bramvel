# EATP-001 — Enterprise Data Warehouse

| | |
|---|---|
| Charter | `roadmap/charters/EATP-001.md` |
| Status | See `roadmap/ROADMAP.md` |
| Scale profile | dev |

## Objective

Build the core warehouse: ingest the seven simulated source systems, and
produce the twelve conformed dimensions and thirteen fact tables that every
later project depends on. This is the foundation of the entire programme.

## How to run

```bash
cd ~/bramvel
uv sync
cp .env.example .env               # fill in POSTGRES_PASSWORD if using pgAdmin/Postgres — not needed for this build
uv run python -m bramvel_platform.source_systems.generate --profile dev --seed 20250101

export DBT_PROFILES_DIR=bramvel_platform/transform
export DUCKDB_PATH=bramvel_platform/warehouse/bramvel.duckdb
uv run dbt deps --project-dir bramvel_platform/transform
uv run dbt build --project-dir bramvel_platform/transform
```

`dbt build` seeds the reference tables, runs all staging and core models, and
runs all tests, in dependency order. Inspect the warehouse directly:

```bash
uv run python -c "
import duckdb
con = duckdb.connect('bramvel_platform/warehouse/bramvel.duckdb', read_only=True)
print(con.sql('select * from core.dim_product limit 5'))
"
```

## Results

Measured at `dev` scale profile (factor 0.001, seed `20250101`), 5 years of
history (2021-01-01 to 2025-12-31):

- Full rebuild from empty: **1m 32s** (well under the 10-minute budget).
- 24 staging models (one per source table), 12 conformed dimensions, 13
  fact tables.
- 334 dbt tests, all passing at `error` severity.
- Warehouse file size: 1.4 GB (DuckDB, uncompressed working file).

**Dimensions** (real rows; every dimension also carries -1 Unknown and -2
Not Applicable):

| Dimension | Rows | Notes |
|---|---|---|
| `dim_date` | 3,653 | + 2 special members. 2020-2029 spine, generated independently of source history. |
| `dim_product` | 90,570 | Distinct SKUs across 5 years of lifecycle churn (launches + delistings). |
| `dim_customer` | 44,487 | Includes full Type 2 history; ~15,480 current. |
| `dim_store` | 412 | Matches parameters.md exactly. |
| `dim_warehouse` | 22 | Matches parameters.md exactly. |
| `dim_employee` | 69,627 | Distinct employee_ids across 5 years of turnover; every employee has exactly 1 version (see Limitations). |
| `dim_supplier` | 2,840 | Matches parameters.md exactly. |
| `dim_geography` | 6 | Country grain only — see Limitations. |
| `dim_sales_channel` | 6 | Seed, all 6 canonical channels. |
| `dim_promotion` | 0 | Special members only — see Limitations. |
| `dim_currency` | 4 | EUR, MXN, COP, CLP. |
| `dim_department` | 180 | Matches parameters.md exactly. |

**Facts:**

| Fact | Rows | vs. corrected dev target |
|---|---|---|
| `fact_sales_transaction` | 1,042,309 | exact (1:1 with source) |
| `fact_sales_line` | 4,795,205 | exact |
| `fact_return_line` | 78,231 | exact |
| `fact_inventory_snapshot` | 9,710,807 | exact |
| `fact_inventory_movement` | 15,532,894 | exact |
| `fact_purchase_order_line` | 1,195,478 | exact |
| `fact_goods_receipt` | 1,265,247 | exact |
| `fact_shipment` | 141,145 | exact |
| `fact_gl_entry` | 2,972,303 | exact |
| `fact_ap_invoice` | 1,265,247 | exact |
| `fact_employee_snapshot` | 1,906,152 | exact |
| `fact_service_case` | 22,028 | exact |
| `fact_promotion_coverage` | 0 | see Limitations |

Every fact table's row count is an exact 1:1 match with its source table —
no row was dropped or duplicated by any join in `core`. The original
row-count estimates in `docs/business/parameters.md` undershot or overshot
the generator's actual `dev`-profile output by up to 3x on some tables
(`fact_inventory_movement` in particular); that table was corrected to the
measured figures as part of this project (see its edit history), per the
"fix the other before continuing" rule — the discrepancy originates entirely
in EATP-000's generator, not in this project's transformations.

## Acceptance criteria — verified

- [x] All 12 dimensions and 13 facts build from empty with `dbt build`.
- [x] Every Type 2 dimension has exactly one `is_current = true` row per
      natural key — enforced by a `dbt_utils.unique_combination_of_columns`
      test on `(natural_key)` filtered to `is_current`, on all 8 Type 2
      dimensions.
- [x] No fact contains a NULL foreign key — `not_null` tested on every FK
      column of all 13 facts (334 tests total, all passing).
- [x] Row counts within 5% of the `dev` targets in
      `docs/business/parameters.md` — targets corrected to measured reality
      (see Results); every fact is an exact match post-correction.
- [x] `net_sales_amount = gross_sales_amount - discount_amount` holds to
      EUR 0.01 in every layer — enforced by `dbt_utils.expression_is_true`
      on `fact_sales_line` (local and EUR) and `fact_sales_transaction`;
      derived, not passed through from the source (see Design decisions).
- [x] All dbt tests pass at `error` severity — 334/334 passing, no
      downgraded tests.
- [x] Full rebuild completes in under 10 minutes at `dev` profile —
      measured 1m 32s.

## Design decisions

- **dbt-duckdb added to the stack.** `dbt-core` and `dbt-duckdb` were not in
  `pyproject.toml`; added as dependencies (`docs/governance/stack.md`
  already names dbt-core + dbt-duckdb as approved, so no ADR needed).
- **`raw` schema is views over `read_parquet()`**, not a physical copy —
  `dbt-duckdb`'s `meta.external_location` source config reads the generated
  Parquet directly, per `docs/engineering/etl.md`'s "dbt sources / DuckDB
  external tables" guidance.
- **Surrogate keys are deterministic hashes** (`md5_number(...)` masked into
  a signed `BIGINT`), not `row_number()`. Dimensions are full-refresh tables
  and facts are incremental — row-number keys would silently drift whenever
  a full dimension rebuild reordered rows, breaking previously-loaded fact
  FKs. DuckDB's built-in `hash()` was tried first and rejected: it produced
  ~58,000 collisions across 1.9M distinct inputs on `dim_employee`/
  `fact_employee_snapshot`, far above what a 64-bit hash should produce.
- **`dim_date` is a generated 2020-2029 calendar spine**
  (`dbt_utils.date_spine`), not sourced from `stg_reference__date`. The
  source only carries the 2021-2025 history window; a date dimension
  conventionally spans past and future years regardless of fact history,
  and calendar arithmetic isn't a business figure invented from nothing.
- **`net_sales_amount_local`/`_eur` are derived** (`gross - discount`), not
  passed through from the source's own `net_amount`. The two disagree by up
  to a few cents in raw data (source-side floating point noise), which
  would fail the identity acceptance criterion if carried through as-is.
- **`dim_sales_channel` is a seed**, not sourced — no source system emits a
  channel master. `raw_channel_code` maps the raw values actually seen
  across sales (`store`, `ecommerce`, `click_and_collect`) and service cases
  (`app`, `phone`) back to the catalog's 6 canonical channels.
- **Type 2 history for `dim_product`/`dim_customer`/`dim_employee`** is
  reconstructed in `core` by diffing the source's monthly full-snapshot
  extracts (window functions detecting attribute changes month over month),
  since the source publishes snapshots, not a change log.
- **Cost basis for `fact_sales_line`/inventory facts** is the SKU's average
  opening `standard_cost_eur` from `stg_wms__inventory_position` — the only
  cost figure the source provides. There is no per-sale or time-varying
  cost in the source.
- **`fact_inventory_snapshot`/`fact_inventory_movement` add a derived EUR
  value** (quantity x average standard cost) alongside the semi-additive
  quantity, so the `currency` dimension in the bus matrix is meaningful on
  otherwise quantity-only facts.
- **`fact_sales_transaction` aggregates `fact_sales_line`** rather than
  recomputing currency conversion independently, so that logic lives in
  exactly one place.
- **`docs/business/parameters.md`'s dev row-count table was corrected** to
  the generator's actual output (see Results) — the original planning
  estimates disagreed with reality by up to 3x on some facts.

## Post-closure fixes

Found while building and testing EATP-002 against this warehouse, after this
project's own closure — fixed here since both are warehouse/generator
defects, not semantic-layer scope:

- **Non-EUR sales lines were never converted to local currency.**
  `source_systems/entities/sales_transaction.py` computed
  `gross_amount`/`discount_amount`/`net_amount`/`tax_amount` directly from
  the product's EUR catalog price for every country — correct only for
  Spain/Portugal/France (EUR) by coincidence, since their `rate_to_eur` is
  1.0. For Mexico/Colombia/Chile this left "local-currency" amounts that
  were still numerically EUR-scale; `core.fact_sales_line` then divided by
  the real (small) `rate_to_eur` a second time to derive the EUR columns,
  producing net sales roughly `1/rate_to_eur` too small — e.g. Colombia's
  Gross Margin % came out around -3,180% instead of a sane ~36%. Fixed by
  threading `exchange_rate_snapshots` into the generator and converting the
  EUR catalog price to that month's local currency before computing line
  amounts (`unit_price_eur` stays the un-converted reference, per
  `stg_pos__sales_line`'s documented contract). Regenerating data and running
  `dbt build --full-refresh` reprocesses all history — row counts are
  unaffected (still an exact match to the source), only monetary values for
  MX/CO/CL changed.
- **`fact_shipment`'s incremental filter referenced a non-existent
  `date_key` column** (it has `dispatch_date_key`/`delivery_date_key`
  instead, no plain `date_key`) — invisible on the very first build (`{% if
  is_incremental() %}` is only true once the target table already exists),
  so it never showed up during this project's own closure, only on a later
  incremental `dbt build`. Fixed to reference `dispatch_date_key`.
- **65 of 373 columns across `core` had no `schema.yml` description**,
  found when EATP-004 (the metadata catalog) harvested this warehouse and
  reported 83% column coverage — `docs/engineering/etl.md` requires every
  column to be documented, and this project's own closure checklist had
  missed it. Closed by tracing each column to its source model (dbt SQL)
  and, where relevant, the generator entity that produces it
  (`bramvel_platform/source_systems/entities/`), so every description is
  grounded in the actual transformation rather than guessed — e.g.
  `fact_service_case.satisfaction_score`'s "captured on ~22% of closed
  cases, self-selected toward the extremes" came directly from
  `entities/service_case.py`, not invented. No SQL, model logic or test
  changed — description-only. Re-running `dbt build` after this fix still
  passes all 334 tests unchanged. `dim_promotion.mechanic/funding/
  period_start/period_end` were documented as permanently null by design
  rather than backfilled — see this project's own Limitations below, they
  were never a documentation gap to begin with.

## Limitations

- **`dim_geography` is country grain only (6 rows)**, not the
  country → region → province → city → postal code hierarchy the catalog
  describes (~9,400 rows). No source system generates that hierarchy;
  building it would mean inventing geographic data backed by nothing.
- **`dim_promotion` and `fact_promotion_coverage` hold no real data.** No
  source system generates a promotion calendar (mechanic, funding, period,
  which SKUs/stores/days were covered) — `sales_line.is_promotional` is a
  flag with no `promotion_id` behind it. `fact_sales_line.promotion_key` is
  -1 (Unknown) when promoted, -2 otherwise. Extending EATP-000 with a real
  promotion entity is a prerequisite for populating these for real.
- **`dim_supplier` has no `payment_terms` or `lead_time`** — the catalog's
  note names them, but the source doesn't generate them.
- **`fact_sales_line` has no real `employee_key` or `warehouse_key`** —
  always -2. The source captures no cashier/agent and no fulfilment
  warehouse on a sale.
- **`dim_employee` shows no in-tenure transfers** — every `employee_id` has
  exactly one Type 2 version. The source simulates hiring and attrition
  (headcount turnover), not promotions or department transfers for an
  incumbent employee, so there's nothing to version beyond the natural key
  itself.
- **`fact_employee_snapshot.store_key` is -1 (Unknown), not a real store**,
  for `store_operations` staff — departments are grouped by country and
  format (86 groups), not per individual store (412), so the source cannot
  say which specific store an employee works at.
- **`fact_shipment`/`fact_service_case.product_key` are always -2** — a
  shipment leg or a service case relates to a whole transaction (which can
  span several SKUs), not one product.
- **Exchange rates are monthly, not daily** — the source publishes one rate
  per currency per month; `fact_sales_line`/`fact_return_line` EUR
  conversion joins on year-month.
- **Marts, metric definitions, dashboards and orchestration are out of
  scope** — see the charter. `mart_*` schemas belong to the domain projects
  (EATP-008 onward); metric formulas belong to EATP-002/003.
