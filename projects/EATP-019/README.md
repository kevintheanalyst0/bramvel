# EATP-019 — Inventory Optimization

| | |
|---|---|
| Charter | `roadmap/charters/EATP-019.md` |
| Status | See `roadmap/ROADMAP.md` |
| Depends on | EATP-017 (`Done`) |

## Objective

Convert EATP-017's demand predictions into a replenishment policy — safety
stock, reorder point and order quantity per SKU-store — with a quantified,
ABC-differentiated trade-off between service level and working capital, at
`dev` scale (docs/business/parameters.md).

## How to run

```bash
cd ~/bramvel
uv sync

export DBT_PROFILES_DIR=bramvel_platform/transform
export DUCKDB_PATH=bramvel_platform/warehouse/bramvel.duckdb

# 1. Build the policy for every eligible SKU-store pair (~2s at dev scale).
#    Writes outputs/replenishment_policy.parquet.
uv run python projects/EATP-019/src/build_policy.py

# 2. Backtest the policy formula across a grid of target service levels on
#    a stratified sample (~4s). Writes outputs/simulation_curve.csv and
#    outputs/simulation_per_series.parquet.
uv run python projects/EATP-019/src/simulation/run_simulation.py

# 3. Build the mart.
uv run dbt build --project-dir bramvel_platform/transform --select marts.inventory.replenishment_policy

# 4. Serve the dashboard.
uv run uvicorn app.main:app --app-dir projects/EATP-019 --port 8019
# -> http://localhost:8019
```

`uv run pytest projects/EATP-019 -q` runs this project's own tests. A
whole-repository `pytest -q` from the root currently fails at *collection*
for many unrelated EATP-0XX projects (`test_app.py` basename collisions —
`import file mismatch`) — a pre-existing condition, confirmed present on
`main` before this project touched anything (`git stash` + rerun reproduces
the same failure with one fewer error). `pytest bramvel_platform
projects/EATP-019 -q` — this project's actual validation scope — passes
cleanly.

## Scope

**Narrowed from the charter's generic "SKU-location" to SKU-store only.**
EATP-017's own forecast — this project's mandatory upstream input — only
predicts demand at real stores (a warehouse never sells, so it never
generates a sales-derived demand signal), and no store-to-warehouse network
topology exists in `docs/catalogs/conformed-dimensions.md` to route a
distribution centre's own replenishment demand from its downstream stores'.
Building that topology from scratch was out of reach without inventing
data the source systems don't generate, so this project computes a policy
for stores only. `projects/EATP-019/src/policy/eligibility.py`'s module
docstring has the full reasoning.

**Fresh Food is excluded entirely**, at every location, not only the
distribution-centre position `docs/domains/inventory.md` already says it
skips. A standard order-up-to policy assumes stock doesn't expire; Fresh
Food's shelf life is on the order of days, and no shelf-life parameter
exists in `docs/business/parameters.md` to model it (hard rule 5 forbids
inventing one). Excluding it removes 2,208 of the 26,068 horizon-1
forecasted SKU-store pairs, leaving 23,860 eligible.

## Method

### Eligible universe

23,860 SKU-store pairs: every pair with both a horizon-1 forecast in
EATP-017's `mart_forecast.demand_sku_location_week` and a current position
in EATP-009's `mart_inventory.inventory_weekly_position_by_sku_location`
(full overlap — every forecasted pair already has a position), excluding
Fresh Food. 412 stores, 18,200 distinct products.

### Demand (`src/policy/demand.py`)

Weekly demand mean = EATP-017's horizon-1 `forecast_demand_units`,
unchanged — this project converts predictions into policy, it does not
re-model demand. Weekly demand std is *implied* by EATP-017's own
calibrated 80% prediction interval: `(upper - lower) / (2 * z_0.90)`, since
an 80% central interval of a normal spans its 10th to 90th percentile.

### Protection interval (`src/policy/lead_time.py`)

There is no per-transfer transit-time field and no store-to-warehouse
network topology to look up a store's "lead time" the way EATP-010 looks
up a warehouse's supplier lead time. The core schema's own comment
describes `TRANSFER_IN`/`TRANSFER_OUT` as modelling "weekly DC-to-store
replenishment", so `protection_interval_weeks_mean` is fixed at 1.0 (the
documented cadence) rather than re-derived from the data.

Its *variability* is measured, not assumed — and this is the one place in
the project where a genuine bug was found and fixed while building it. The
first implementation measured the mean calendar-day gap between a
SKU-store's consecutive `TRANSFER_IN` events directly: ~546 days (78
weeks) network-wide, not 7. `docs/business/parameters.md`'s scaling rule
shrinks fact-row volume to the `dev` factor (0.001) while every dimension
keeps full cardinality, so a SKU-store's replenishment events are ~1000x
rarer in the generated data than the real cadence — using that raw figure
would have been the same class of error EATP-016/017 already document
fixing elsewhere in this repository: mistaking a scale-factor artefact for
a real business quantity.

The fix: for a thinned point process, the *mean* inter-event gap scales
with `1/rate` but the *coefficient of variation* (`std / mean`) does not —
thinning stretches the timeline without changing its relative shape. So
this measures gap days' CV (scale-invariant) and applies it to the
documented true-scale mean instead of using the scale-distorted mean
directly. Sanity check performed while fixing this: two independent CV
estimates — pooled across every gap (0.749) and averaged per-series with
2+ gaps of their own (0.712) — land within 5% of each other despite very
different sample sizes, the kind of agreement a scale artefact would not
produce.

Three-tier fallback for the CV estimate (own series → pooled
`(category, store_format)` bucket → network-wide), same shape as
EATP-017's own censoring-correction fallback: median `TRANSFER_IN` count
per SKU-store is 1 across the full 5-year history, so only **8.0%** of
series have the ≥3 events needed to estimate their own CV; the rest use
the pooled bucket estimate.

### Service level target (`src/policy/service_level.py`)

No formula exists in `docs/catalogs/kpi-catalog.md` for a service level
target — a policy choice, not a measured business figure — so this is an
explicit EATP-019 design decision, the standard textbook convention
(Silver, Pyke & Peterson), same treatment EATP-009 gave its own ABC
revenue-share thresholds:

| ABC class | Target service level | Basis |
|---|---|---|
| A | 98% | ~80% of revenue — tightest target |
| B | 95% | Next 15% of revenue |
| C | 90% | Long tail — loosest target |

No further category-level differentiation is applied — no catalog or
parameter file gives grounds to set one, and inventing a per-category
multiplier would violate hard rule 5. Category-level differentiation here
is binary: Fresh Food is excluded, every other category shares the
ABC-driven targets.

### Safety stock, reorder point, order quantity (`src/policy/formula.py`)

King's formula, for a periodic-review system where both demand and the
protection interval are random:

```
SS = Z * sqrt(L * sigma_d^2 + d^2 * sigma_L^2)
reorder_point = order_up_to_level = d * L + SS
order_quantity = max(reorder_point - on_hand_quantity, 0)
```

Reorder point and order-up-to level are the same number here because
replenishment is periodic (weekly review), not continuous-review — the
charter asks for both names, so both columns exist in the mart, carrying
the same value, documented rather than silently duplicated. No EOQ is
computed: it needs a fixed ordering cost and a holding cost rate, and
neither exists in `docs/business/parameters.md`.

### Simulation (`src/simulation/`)

A periodic-review (R, S) backtest against historical `fact_sales_line`
demand (raw `sold_quantity`, not EATP-017's own private censoring
correction — never published to a mart — same simplification EATP-017's
own dashboard documents for its heatmap; consequence: achieved service
level here is a mild upper bound against true, uncensored demand), run on
a stratified sample of 150 series per ABC class (450 total, not the full
population — the production policy already covers every eligible series;
this backtest's job is to show the trade-off shape), swept across 8 target
service levels (80% to 99%).

## Simulated impact (dev scale — do not read as full-scale EUR figures)

| | |
|---|---|
| Eligible SKU-store pairs | 23,860 |
| Safety stock investment | €135,331 |
| Reorder point investment (total working capital target) | €147,128 |
| Current on-hand value | €63,365 |
| SKUs needing reorder right now | 23,621 of 23,860 |

The service-level/inventory-value curve (`outputs/simulation_curve.csv`,
"Service Level Trade-off" tab): achieved service level ranges **99.56% at
an 80% target to 99.82% at a 99% target**, while average inventory value
per series rises from **€2.06 to €5.12** (~2.5x) over the same range. The
curve is real but visually flat near the ceiling — a genuine dev-scale
finding, not a chart artefact: at this scale, weekly demand per SKU-store
is typically under 1 unit, so even a modest buffer already secures a
near-perfect service level, and pushing the target further mostly buys
diminishing, expensive protection against an already-rare stockout. At
full scale, where weekly demand per SKU-store is materially higher, the
same formula would show a more pronounced curve — this is a property of
`dev`-scale demand sparsity (documented at length in EATP-017's own
README), not of the policy formula itself.

## Assumptions and limitations

- **SKU-store grain only** — no distribution-centre or regional-warehouse
  policy is computed (see "Scope" above).
- **Fresh Food excluded entirely** — no shelf-life parameter exists to
  model its perishability.
- **Protection interval mean is fixed at 1 week** (the documented
  DC-to-store replenishment cadence), not empirically re-derived — its raw
  empirical mean is corrupted by the `dev` scale factor (see "Method"
  above). Its variability *is* empirically measured (scale-invariant CV).
- **Demand std is implied by EATP-017's prediction interval**, not
  independently re-estimated from historical variance.
- **Simulation demand is raw, not censoring-corrected** — a past stockout
  week's suppressed sales understate true demand, so achieved service
  level in the backtest is a mild upper bound.
- **No EOQ** — order quantity is the data-only top-up a periodic system
  uses (reorder point minus on-hand), not a cost-minimising batch size;
  no ordering/holding cost parameters exist to compute one.
- **Standard cost is derived, not looked up** — no product-cost dimension
  is exposed in `core`/`mart_*` (consumption projects never read `stg`),
  so `src/policy/cost.py` derives it from
  `on_hand_value_eur / on_hand_quantity`, averaged over every positive
  snapshot for the product, network-wide.

## Deliverables

| Path | What |
|---|---|
| `projects/EATP-019/src/policy/` | Eligibility, demand, protection interval, service level, formula, cost |
| `projects/EATP-019/src/simulation/` | Periodic-review backtest engine and orchestrator |
| `bramvel_platform/transform/models/marts/inventory/replenishment_policy.sql` | Policy output, one row per SKU-store |
| `projects/EATP-019/app/` | FastAPI + ECharts dashboard (bubble chart, per visualization-guide.md) |
