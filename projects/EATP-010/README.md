# EATP-010 — Procurement Intelligence

| | |
|---|---|
| Charter | `roadmap/charters/EATP-010.md` |
| Status | See `roadmap/ROADMAP.md` |
| Depends on | EATP-001, EATP-002, EATP-003 (all `Done`) |

## Objective

Supplier and purchasing analytics: spend, delivery reliability, lead times,
price variance and supplier concentration across the 2,840-supplier network,
at `dev` scale.

## How to run

```bash
cd ~/bramvel
uv sync

# 1. Warehouse must already be built (EATP-001) -- this project reads it,
#    and also rebuilds fact_purchase_order_line (see "What was built" below,
#    a new column was added to it) and mart_procurement.
export DBT_PROFILES_DIR=bramvel_platform/transform
export DUCKDB_PATH=bramvel_platform/warehouse/bramvel.duckdb
uv run dbt build --project-dir bramvel_platform/transform --select fact_purchase_order_line+ --full-refresh

# 2. Serve the dashboard (reads `core` and `mart_procurement` live on every
#    request -- no export step, no second server)
uv run uvicorn app.main:app --app-dir projects/EATP-010 --port 8010
# -> http://localhost:8010
```

`uv run pytest projects/EATP-010 -q` runs this project's own tests, scoped
per `docs/governance/standards.md`'s safe invocation pattern -- never a bare
`uv run pytest` at the repo root. `uv run pytest bramvel_platform/semantic -q`
covers the two shared-registry metric fixes this project made (see below).

## What was built

### 1. Two bugs fixed in shared platform files

Both predate this project (registered during EATP-002/003) and directly
blocked its acceptance criteria. Full account in `docs/model.md`; summary:

- **OTIF % / On-Time Delivery % / Fill Rate %** counted `CANCELLED` and
  still-`OPEN` lines in the denominator, contrary to
  `docs/domains/procurement.md`'s rule that cancelled lines are excluded from
  every performance metric. Fixed in
  `bramvel_platform/semantic/registry/procurement.yaml` (scoped to
  `status = 'RECEIVED'`). Measured OTIF moved from 89.25% to 91.07%
  full-history — the difference between failing and passing the charter's
  ±0.5 point criterion against the 91.4% generator parameter.
- **Supplier Lead Time / Lead Time Variability** used the fact's last/final
  receipt date, but `docs/domains/procurement.md` requires lead time to use
  the *first* receipt date (a deliberately different question from OTIF's
  "evaluated at final receipt"). `fact_purchase_order_line` had no
  first-receipt column at all — added `first_receipt_date_key`
  (`bramvel_platform/transform/models/core/facts/fact_purchase_order_line.sql`),
  then repointed both metrics at it. Measured average lead time moved from
  9.74 to 9.26 days full-history. Verified against a sample in
  `docs/model.md`.

### 2. `mart_procurement`

`bramvel_platform/transform/models/marts/procurement/`. Two dbt tables —
everything else the dashboard needs resolves through the semantic layer
directly (design rationale for why only these two need a mart, in
`docs/model.md`):

| Table | Grain | Rows (`dev`, full history) |
|---|---|---|
| `procurement_supplier_scorecard` | current supplier (all 2,840, including zero-order ones) | 2,840 |
| `procurement_spend_by_supplier_category_warehouse` | supplier × category × warehouse | 35,760 |

46/46 dbt tests passing (22 schema tests on the two mart tables + the
existing `fact_purchase_order_line` suite, re-run after its full-refresh).

`quality_proxy_pct` and `price_index_pct` on the scorecard are EATP-010
design decisions, not catalog metrics — no defect field or standard-cost
baseline exists in the generated source data. Full rationale in
`docs/model.md`.

### 3. Dashboard (`app/`)

FastAPI + Apache ECharts, four tabs matching the charter's report sections
(Spend Analysis, Supplier Scorecard, Lead Times, Price & Concentration).
Every KPI and dimensional breakdown the semantic layer already exposes calls
`bramvel_platform.semantic.engine.resolver.resolve()` directly (ADR-008 /
ADR-015); the Sankey, the full supplier scorecard and the lead-time
histogram read `mart_procurement` / `core` directly, per
`docs/architecture/platform.md` (same precedent EATP-009 set). Full
architecture in `docs/model.md`.

Also fixed, in the shared chart library (`platform/design/static/charts.js`,
not project-local): `buildBubble`/`buildScatter` always forced their value
axes to start at 0, which collapsed every bubble into one corner for a
tightly-clustered metric like price index (85–115) or OTIF % (60–100%) — a
misleading chart, not just a style nit. Added an opt-in `axisScale` option
(default off, zero effect on any other caller). Detail in `docs/model.md`.

## Results

Measured at `dev` scale profile, full history (2021-01-01 to 2025-12-31)
unless noted.

| | Value |
|---|---|
| Purchase Spend, FY2025 | €5.23M |
| Purchase Orders, FY2025 | 1,236 |
| OTIF % (RECEIVED lines only) | **91.07%** (target 91.4%, within 0.33 points) |
| Supplier Concentration %, FY2025 (top 10 suppliers) | 22.4% |
| Avg Lead Time (first receipt date) | 9.26 days |
| Lead Time Variability (stddev) | 5.42 days |
| Active suppliers ranked | 2,840 (1,568 with order history, individually ranked; 1,272 with none, tied last) |
| Cancelled lines | 18,005 of 1,195,478 (1.5%), €410,585.93 in never-fulfilled committed spend — visible in the spend mart, excluded from every performance metric |

## Acceptance criteria — verified

- [x] **OTIF lands within 0.5 points of the 91.4% generator parameter** —
      91.07% full-history, 0.33 points off. (The dashboard's own FY2025-only
      KPI card reads 90.85%, 0.55 points off — a smaller sample landing just
      outside tolerance by chance, since `otif_rate` is a static per-supplier
      long-run parameter, not a fiscal-year target. Full-history is the
      correct verification basis and is what's reported above; the FY2025
      card is intentionally a current-year snapshot, the same convention
      EATP-009 used for its rate metrics.)
- [x] **Cancelled lines are excluded from performance metrics but visible in
      spend** — `otif_pct`, `on_time_delivery_pct`, `fill_rate_pct`,
      `supplier_lead_time` and `lead_time_variability` all scope to
      `status = 'RECEIVED'`; `purchase_spend` and
      `procurement_spend_by_supplier_category_warehouse`'s
      `cancelled_line_count` / `cancelled_ordered_amount_eur` columns keep
      cancelled lines visible (€410,585.93 committed, never spent).
- [x] **Supplier scorecard ranks all 2,840 active suppliers** — verified by
      `tests/test_app.py::test_supplier_scorecard_shape` and the mart's own
      `unique_combination_of_columns` test on `supplier_key`; every row gets
      an `overall_rank`, including the 1,272 suppliers with no order history
      (tied last, not scored 0).
- [x] **Lead time uses first receipt date, verified against a sample** —
      `first_receipt_date_key` added to `fact_purchase_order_line`; sample
      `PO00000003` line 131 (two goods receipts, 2021-01-25 and
      2021-01-30): `first_receipt_date_key` = 2021-01-25 (correct),
      `receipt_date_key` (OTIF's last-receipt column, unchanged) =
      2021-01-30. Full detail in `docs/model.md`.

## Design decisions

See `docs/model.md` for the full account: the two shared-platform bugs found
and fixed, why the mart has exactly two tables (and not more), the
`quality_proxy_pct` / `price_index_pct` design decisions, the Sankey's
Supplier → Category → Warehouse-type interpretation of the visualization
guide's chart mapping, and the `charts.js` axis-scaling fix.

## Limitations

- **`price_index_pct` is a local design decision, not the catalog's Purchase
  Price Variance** — `purchase_price_variance` stays `status: blocked` in
  the registry (no standard-cost baseline exists in the source data); the
  Price & Concentration tab surfaces the blocked reason directly rather than
  silently omitting the metric.
- **Promised-date renegotiation (~6% of orders) still flatters on-time
  performance** — a documented, accepted synthetic-data characteristic
  (`docs/domains/procurement.md`), not something this project's OTIF fix
  addresses or could address, since the warehouse only ever receives the
  renegotiated date.
- **Three-way matching tolerances differ by country** — `docs/domains/
  procurement.md`'s existing note; not evaluated by this project, since
  `fact_ap_invoice` (invoice verification) is out of this charter's scope.

## Permanent knowledge (Phase 5)

- `docs/catalogs/kpi-catalog.md` — updated the Procurement table's notes for
  OTIF %, On-Time Delivery %, Fill Rate %, Supplier Lead Time and Lead Time
  Variability to state the `RECEIVED`-only and first-vs-last-receipt-date
  scoping; added a "Receipt date (Procurement)" row to the "Contested
  definitions — settled" section documenting the first/last receipt date
  split, the same style already used there for "On-Time Delivery %".
- `bramvel_platform/semantic/registry/procurement.yaml` — fixed `otif_pct`,
  `on_time_delivery_pct`, `fill_rate_pct` (status scoping) and
  `supplier_lead_time`, `lead_time_variability` (first-receipt-date column).
- `bramvel_platform/transform/models/core/facts/fact_purchase_order_line.sql`
  — added `first_receipt_date_key` column (additive; `receipt_date_key`
  unchanged), plus its schema/test entry in `_facts_procurement__schema.yml`.
- `platform/design/static/charts.js` — added `axisScale` option to
  `buildBubble` and `buildScatter` (default off, backward compatible).
- No new dimension, fact table or ADR — `first_receipt_date_key` is a new
  *column* on an existing fact, not a new fact table.
