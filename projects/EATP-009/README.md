# EATP-009 — Inventory Intelligence

| | |
|---|---|
| Charter | `roadmap/charters/EATP-009.md` |
| Status | See `roadmap/ROADMAP.md` |
| Depends on | EATP-001, EATP-002, EATP-003 (all `Done`) |

## Objective

The inventory analytical layer: a `mart_inventory` dbt schema plus a
dashboard answering stock position, turnover, availability, excess and
shrinkage across the 434-location network, at `dev` scale.

## How to run

```bash
cd ~/bramvel
uv sync

# 1. Warehouse must already be built (EATP-001) -- this project reads it.
export DBT_PROFILES_DIR=bramvel_platform/transform
export DUCKDB_PATH=bramvel_platform/warehouse/bramvel.duckdb
uv run dbt build --project-dir bramvel_platform/transform --select marts.inventory

# 2. Serve the dashboard (reads `core` and `mart_inventory` live on every
#    request -- no export step, no second server)
uv run uvicorn app.main:app --app-dir projects/EATP-009 --port 8009
# -> http://localhost:8009
```

`uv run pytest projects/EATP-009 -q` runs this project's own tests, scoped
per `docs/governance/standards.md`'s safe invocation pattern -- never a
bare `uv run pytest` at the repo root.

## What was built

### 1. `mart_inventory`

`bramvel_platform/transform/models/marts/inventory/`. Three dbt tables:

| Table | Grain | Rows (`dev`, 5yr history) |
|---|---|---|
| `inventory_weekly_position_by_sku_location` | SKU, location, week | 9,710,807 |
| `inventory_movement_weekly_by_location` | week, location, movement type | 307,147 |
| `inventory_abc_classification_by_sku` | current SKU | 90,570 |

37 schema tests + 2 singular reconciliation tests against `core`, all
passing. Full design detail (including a real bug found and fixed during
Phase 4 validation) in `projects/EATP-009/docs/model.md`.

### 2. Dashboard (`app/`)

FastAPI + Apache ECharts, four tabs matching the charter's report sections
(Network Position, Availability, Excess & Slow Movers, Shrinkage). Every
KPI and dimensional breakdown the semantic layer already exposes calls
`bramvel_platform.semantic.engine.resolver.resolve()` directly (ADR-008 /
ADR-015) -- the three views needing row-level detail (category × country
heatmap, stock-aging histogram, ranked slow-mover list) read
`mart_inventory` directly instead, per `docs/architecture/platform.md`.
Full architecture in `projects/EATP-009/docs/model.md`.

## Results

Measured at `dev` scale profile (2021-01-01 to 2025-12-31):

| | |
|---|---|
| Inventory Value, latest snapshot (2025-12-31) | €2,202,007,696.71 |
| On-Hand Units, latest snapshot | 49,488,492 |
| In-Stock Rate %, FY2025 | 60.4% |
| Excess Inventory Value (days of supply > 90), latest snapshot | €46.6M |
| Shrinkage %, FY2025 | 2.3% |
| ABC split (SKU count) | A 41,856 · B 21,823 · C 26,891 |
| **Page load, measured with Playwright** | **1.86s** |
| Browser console errors across all 4 tabs | 0 |
| dbt tests on `mart_inventory` | 40/40 passing |
| This project's own tests (`tests/test_app.py`) | 5/5 passing |

## Acceptance criteria — verified

- [x] **Semi-additive measures never sum across time anywhere in the
      report** — `inventory_weekly_position_by_sku_location` carries
      `on_hand_quantity`/`on_hand_value_eur` through unchanged from
      `fact_inventory_snapshot`, never aggregated across `date_key`; every
      dashboard KPI reads them through the semantic layer's semi-additive
      "latest snapshot in period" resolution, never `time_semantics=sum`.
- [ ] **Stockout rate lands within 0.3 points of the 3.1% generator
      parameter** — **not met.** Measured stockout rate (FY2025,
      `on_hand_quantity = 0` at the weekly snapshot grain the warehouse
      stores) is **39.6%**, not 3.1%. Verified this is a `core` data
      characteristic, not a bug in this project's own logic:
      `core.fact_inventory_snapshot` itself already shows 30–41% stockout
      depending on year (rising over the 5-year history), and every
      `is_stockout` flag in the mart is a direct, untransformed
      `on_hand_quantity = 0` read off that fact. Consistent with a second,
      independently-verified defect (see below): on-hand inventory is
      ~24× FY2025 units sold, meaning the standing stock itself is
      miscalibrated against demand at a scale the 3.1% target never
      anticipated. This traces to the EATP-000 generator / EATP-001
      warehouse build (both `Done`, outside EATP-009's scope), the same
      class of finding as EATP-008's documented Average Ticket defect.
      Reported here rather than silently forced to pass — see
      `docs/model.md` for the full investigation.
- [x] **In-transit stock is reported separately, not double counted** —
      by construction, not by an explicit bucket: a unit is decremented
      from its source location via a `TRANSFER_OUT` movement and only
      later incremented at the destination via `TRANSFER_IN`; the two
      movement types reconcile to the cent
      (`inventory_movement_weekly_by_location`: TRANSFER_IN
      €343,543,611.95 = -TRANSFER_OUT exactly). No snapshot row exists for
      "stock in transit," so it can never be double-counted -- it is
      simply, correctly, absent from both locations' totals during the
      transit window, the same known behaviour already documented in
      `docs/domains/inventory.md`.
- [x] **Inventory value reconciles to `core` within EUR 0.01** — measured
      **exact** match (€0.00 variance), both summed across the full
      9,710,807-row history and at the latest snapshot alone
      (€2,202,007,696.71 both sides). Enforced by
      `reconcile_mart_inventory_weekly_position_vs_core`, passing.
- [x] **ABC classification covers 100% of active SKUs** — all 90,570
      current SKUs in the actual built `dim_product` table are classified
      (not just SKUs with sales — zero-revenue SKUs are included and land
      in class C). Enforced by a `not_null` test on `abc_class` and a
      `unique`/`not_null` test on `product_key` against every current
      product; both passing.

## Design decisions

See `projects/EATP-009/docs/model.md` for the full account, including: why
the presentation layer reads both the semantic layer and `mart_inventory`
directly (and why that's different from EATP-008, which avoided the mart
entirely), the ABC classification convention (not in any catalog — an
EATP-009 design decision), and the `store_key = -2` join bug this project's
own Phase 4 validation found and fixed in `inventory_weekly_position_by_sku_location`.

## Limitations

- **Stockout Rate / Inventory Turnover / Days of Inventory inherit a
  generator-level demand/stock miscalibration** — see the acceptance
  criteria section above and `docs/model.md`'s "Known data limitations".
  Every ratio and rate metric here uses the correct, already-implemented
  kpi-catalog formula; the absolute figures are not what the business
  narrative in `docs/business/parameters.md` would predict.
- **`days_of_supply` / Excess & Slow Movers is sparse at `dev` scale** —
  ~98% of on-hand inventory value has no matching sales in its trailing
  90-day window at this profile's fact volume, so most SKU-locations
  cannot be evaluated for excess at all (not flagged healthy — simply not
  evaluable). Directionally correct, materially incomplete at `dev`;
  `docs/model.md` has the full explanation.
- **ABC classification is much flatter than a real-world Pareto curve**
  (46% of SKUs in class A, not ~20%) — a synthetic-data characteristic
  (near-uniform per-SKU revenue), not a classification bug. Detail in
  `docs/model.md`.
- **`inventory_abc_classification_by_sku` covers 90,570 SKUs, not the
  ~68,000 in `docs/business/parameters.md`** — the actual built
  `dim_product` table has always had this row count (an EATP-001
  characteristic predating this project); the mart classifies against the
  physical warehouse, not the narrative figure.

## Permanent knowledge (Phase 5)

- No new metric was introduced — every Inventory metric used here was
  already registered in `bramvel_platform/semantic/registry/inventory.yaml`
  before this project started (EATP-002/003).
- `docs/catalogs/glossary.md` — added "ABC classification" (its Pareto
  convention: 80% / 95% / 100% cumulative revenue thresholds for A/B/C).
  Not added to `docs/catalogs/kpi-catalog.md`, since it is a SKU
  segmentation rule local to this mart, not a metric formula; full
  rationale in `docs/model.md`.
- No new dimension, fact, ADR, architecture or stack change.
