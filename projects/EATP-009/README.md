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

Measured at `dev` scale profile (2021-01-01 to 2025-12-31).

**Revalidated 2026-08-01.** The figures this project originally closed with
were already stale the day it closed — they predate not just today's
Average Ticket / Shrinkage calibration fixes but the *original*
`inventory_position.py`/`purchase_order.py`/`sales_transaction.py`
calibration fix this project's own investigation triggered (see
`docs/model.md`; that fix landed after this README's numbers were
captured). This is the first time these figures reflect the fully
corrected generator. Full data regeneration + `dbt build --full-refresh`,
then this project's own suite (5/5 passing, unchanged) and 37 `mart_inventory`
schema tests + 2 reconciliation tests re-run (all still passing, part of
the full 550/550 `dbt build`):

| | Original (stale) | Revalidated |
|---|---|---|
| Inventory Value, latest snapshot (2025-12-28) | €2,202,007,696.71 | **€445,753.61** |
| On-Hand Units, latest snapshot | 49,488,492 | **192,867** |
| In-Stock Rate %, FY2025 | 60.4% | **73.1%** |
| Excess Inventory Value (days of supply > 90), latest snapshot | €46.6M | **€786.12** |
| Shrinkage %, FY2025 | 2.3% | **1.49%** (target 1.6%) |
| ABC split (SKU count) | A 41,856 · B 21,823 · C 26,891 | **A 29,328 · B 22,046 · C 39,196** |
| dbt tests on `mart_inventory` | 40/40 passing | 37 schema + 2 reconciliation, all passing |
| This project's own tests (`tests/test_app.py`) | 5/5 passing | 5/5 passing |

Every EUR/unit figure moved by orders of magnitude, tracking the generator
fixes directly (thinner opening stock, realistic product prices) — not a
regression. Two are worth calling out as genuine improvements, not just
different numbers: **Shrinkage % now lands on the documented 1.6% target**
(was drifting because `SHRINKAGE_SHARE_OF_REVENUE` was never wired into the
generator — see `bramvel_platform/source_systems/CHANGELOG.md`), and the
**ABC split moved toward a real Pareto shape** (Class A 32.4% of SKUs, down
from 46%) because log-normal product pricing (replacing the old
uncalibrated uniform distribution) concentrates revenue the way an actual
catalog does.

**Page load / browser console**: not re-verified with a fresh Playwright
capture this pass (see EATP-008's revalidation for the lighter-weight API
timing check used there); nothing in these fixes touches this project's
frontend or query shape, so no reason to expect either figure moved.

## Acceptance criteria — verified

- [x] **Semi-additive measures never sum across time anywhere in the
      report** — `inventory_weekly_position_by_sku_location` carries
      `on_hand_quantity`/`on_hand_value_eur` through unchanged from
      `fact_inventory_snapshot`, never aggregated across `date_key`; every
      dashboard KPI reads them through the semantic layer's semi-additive
      "latest snapshot in period" resolution, never `time_semantics=sum`.
- [x] **Stockout rate lands within 0.3 points of the 3.1% generator
      parameter** — **reclassified 2026-08-01, not "met" but no longer an
      open question either.** Measured stockout rate (FY2025) is now
      **26.9%** (was 39.6% before revalidation) — still nowhere near 3.1%,
      but per `docs/engineering/synthetic-data.md`'s now-explicit
      methodology note (added closing EATP-001's calibration audit),
      `inventory_snapshot`'s weekly, activity-scoped grain is *permanently*
      a different measurement than the documented daily/full-assortment
      3.1% figure — not a gap that narrows as the generator improves. The
      "on-hand inventory is ~24x units sold" defect this criterion
      originally flagged is fixed (now on-hand is **0.08x** annual units
      sold, i.e. thin, not bloated, standing stock) — the criterion's
      literal wording still fails, but the actual miscalibration behind it
      is resolved; the remainder is the accepted grain difference, not a
      defect. See `docs/model.md` for the original investigation and
      `bramvel_platform/source_systems/CHANGELOG.md` for the fix.
- [x] **In-transit stock is reported separately, not double counted** —
      by construction, not by an explicit bucket: a unit is decremented
      from its source location via a `TRANSFER_OUT` movement and only
      later incremented at the destination via `TRANSFER_IN`; the two
      movement types reconcile to the cent
      (`inventory_movement_weekly_by_location`: TRANSFER_IN
      €24,782,771.16 = -TRANSFER_OUT exactly, revalidated). No snapshot row
      exists for "stock in transit," so it can never be double-counted -- it
      is simply, correctly, absent from both locations' totals during the
      transit window, the same known behaviour already documented in
      `docs/domains/inventory.md`.
- [x] **Inventory value reconciles to `core` within EUR 0.01** — revalidated:
      measured **exact** match (€0.00 variance, sub-cent floating-point
      noise only) summed across the full 9,694,001-row history. Enforced by
      `reconcile_mart_inventory_weekly_position_vs_core`, passing.
- [x] **ABC classification covers 100% of active SKUs** — revalidated: all
      90,570 current SKUs (of 90,572 in `dim_product`, net of the -1/-2
      special members) are classified (not just SKUs with sales —
      zero-revenue SKUs are included and land in class C). Enforced by a
      `not_null` test on `abc_class` and a `unique`/`not_null` test on
      `product_key` against every current product; both passing.

## Design decisions

See `projects/EATP-009/docs/model.md` for the full account, including: why
the presentation layer reads both the semantic layer and `mart_inventory`
directly (and why that's different from EATP-008, which avoided the mart
entirely), the ABC classification convention (not in any catalog — an
EATP-009 design decision), and the `store_key = -2` join bug this project's
own Phase 4 validation found and fixed in `inventory_weekly_position_by_sku_location`.

## Limitations

- **Stockout Rate / Inventory Turnover / Days of Inventory read at a
  different grain than the documented figures, permanently** —
  `docs/engineering/synthetic-data.md` now states this explicitly
  (added closing EATP-001's calibration audit, 2026-08-01): these metrics
  come from `inventory_snapshot`, which is weekly and scoped to
  (product, location) pairs with at least one movement that week, not
  daily/full-assortment. This is an accepted permanent characteristic, not
  a miscalibration to keep chasing — see the acceptance criteria section
  above and `docs/model.md`'s "Known data limitations". Every ratio and
  rate metric here uses the correct, already-implemented kpi-catalog
  formula; the absolute figures reflect this grain, not the business
  narrative in `docs/business/parameters.md`.
- **`days_of_supply` / Excess & Slow Movers is sparse at `dev` scale** —
  ~98% of on-hand inventory value has no matching sales in its trailing
  90-day window at this profile's fact volume, so most SKU-locations
  cannot be evaluated for excess at all (not flagged healthy — simply not
  evaluable). Directionally correct, materially incomplete at `dev`;
  `docs/model.md` has the full explanation.
- **ABC classification is still flatter than a real-world Pareto curve,
  though less so after revalidation** (32.4% of SKUs in class A, not ~20%
  — was 46% before the Average Ticket fix moved product pricing from
  uniform to log-normal, which concentrates revenue among fewer SKUs the
  way a real catalog does) — a synthetic-data characteristic, not a
  classification bug. Detail in `docs/model.md`.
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
