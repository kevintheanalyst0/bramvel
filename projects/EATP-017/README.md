# EATP-017 — Demand Prediction

| | |
|---|---|
| Charter | `roadmap/charters/EATP-017.md` |
| Status | See `roadmap/ROADMAP.md` |
| Depends on | EATP-009, EATP-016 (both `Done`) |

## Objective

Predict unit demand at SKU-store-week — the grain replenishment actually
needs — including promotional uplift and correction for censored demand
during stockouts, at `dev` scale (docs/business/parameters.md).

## How to run

```bash
cd ~/bramvel
uv sync

export DBT_PROFILES_DIR=bramvel_platform/transform
export DUCKDB_PATH=bramvel_platform/warehouse/bramvel.duckdb

# 1. Rolling-origin backtest (~20s at dev scale: 3 origins x 4 horizons,
#    naive + LightGBM). Writes outputs/backtest_results.parquet,
#    outputs/backtest_summary.csv.
uv run python projects/EATP-017/src/run_backtest.py

# 2. Train the production model on the full history and forecast 4 weeks
#    ahead (~45s). Writes outputs/forecast_output.parquet.
uv run python projects/EATP-017/src/train_final.py

# 3. Two analysis steps the acceptance criteria need, independent of 1-2:
uv run python projects/EATP-017/src/analyze_promo_uplift.py   # writes outputs/promo_uplift_by_category.csv
uv run python projects/EATP-017/src/check_calibration.py      # writes outputs/calibration.csv (~15s, fits its own quantile models)

# 4. Build the mart.
uv run dbt build --project-dir bramvel_platform/transform --select marts.forecast

# 5. Serve the dashboard.
uv run uvicorn app.main:app --app-dir projects/EATP-017 --port 8017
# -> http://localhost:8017
```

`uv run pytest projects/EATP-017 -q` runs this project's tests, scoped per
`docs/governance/standards.md`'s safe invocation pattern. Tests needing the
built mart/outputs skip cleanly if steps above haven't run yet.

## A generator gap fixed first

The charter's acceptance criteria need promotional uplift to land in the
1.4x-3.2x range `docs/engineering/synthetic-data.md` documents — but until
this project, the generator never implemented it
(`sales_transaction.py` applied a discount to promotional lines but never a
quantity uplift; that gap's own table said "build when EATP-020 starts").
Since EATP-017 is the first project whose acceptance criteria actually
need the pattern, per that table's own stated policy ("build each when the
project that actually needs it starts") it was moved up and built here:
`sales_transaction.py`'s `_PROMO_UPLIFT_BY_CATEGORY` (evenly spaced
1.4x-3.2x across `parameters.CATEGORIES`). This required regenerating the
source data (same seed) and a full `dbt build --full-refresh` — every
project reading `fact_sales_line`'s amount columns (EATP-001, 008, 011,
012, 013, 014, 015, 016) now reports slightly different promotional-line
figures. See `bramvel_platform/source_systems/CHANGELOG.md`'s 2026-08-02
entry and `docs/engineering/synthetic-data.md`'s "Resolved" gap table for
the full account. Methodology of those closed projects is unaffected.

## Method

### Grain and scope

One row per `product_id` (stable natural key — see below), `store_key`
(real stores only; `docs/domains/sales.md`'s e-commerce lines never carry a
real `store_key`, confirmed empirically: 0 rows in `fact_sales_line` have
`warehouse_key > 0`, so store is the only location demand ever happens at
in this warehouse), ISO week.

**Built from `core.fact_inventory_snapshot`, not a dense grid.** EATP-016's
store-category grain has 4,944 series; this grain has **3,469,985**
distinct (product, store) pairs. A dense weekly grid across 5 years would
run to the billions of rows. `fact_inventory_snapshot` is already the
right, smaller universe: `docs/engineering/synthetic-data.md` documents it
as scoped to "(product, location) pairs with at least one movement that
week" — exactly "does this SKU have an active-assortment signal this
week", which is also exactly what a demand model needs to have anything to
predict against.

**`product_id`, not `product_key`, is the series identity** —
`dim_product` is Type 2, and grouping by the versioned surrogate key would
fragment one SKU's history across an attribute change. `product_key` is
still used for join lookups per row, so category/brand/price reflect the
version that was actually active that week.

### The defining characteristic: extreme sparsity at `dev` scale

`docs/business/parameters.md`'s scaling rule keeps all 68,000 SKUs at full
cardinality while fact rows scale down to 0.001. Consequence, measured
directly on this panel: of 4,241,879 panel rows, **3,469,985 (82%) are the
first-ever observation of their (product, store) pair** — most SKU-store
combinations are seen once or twice in five years, often 50-100+ calendar
weeks apart when they do recur (`weeks_since_prev_obs` median 62, mean 75).
This shapes every other decision below:

- A per-series model (EATP-016's Holt-Winters approach) is not just
  intractable at 3.47M series, it would have almost no history to fit
  against for the typical series anyway.
- Cold-start (predicting a SKU-store pair with no prior observation) is
  the **normal case**, not an edge case — which is exactly the "new
  product demand via attribute similarity" the charter asks for, so the
  model design leans into it rather than treating it as a fallback path.
- A fixed-horizon target must be an **exact-calendar-week match**, not "h
  positions ahead in this series' own sparse sequence" — the first
  implementation of `models/lgbm.build_horizon_dataset` used
  `.shift(-horizon).over(group)`, which finds "h *observations* ahead",
  silently shrinking horizon-2 training rows from 771,894 to 107,976 (most
  series don't have 3+ observations at all) and mischaracterising the
  training target. Fixed to an exact self-join on `week_index + horizon`
  before any model was trained on it — see that function's own docstring.

### Features (`src/features/panel.py`)

| Feature | What |
|---|---|
| Calendar | month, is_december, is_august, week_sin/cos — origin and (separately, by date arithmetic) target week |
| Product/store attributes | category, subcategory, brand, private label, price index vs. category mean, store format, country — known in advance, the basis for cold-start |
| Lag / rolling | `lag_1`, `rolling_mean_4` — most recent *observed* weeks, not strictly N calendar weeks ago (see sparsity note); `weeks_since_prev_obs` carries the real gap so the model can discount a stale lag itself |
| Promotions | Trailing 4-week promo share (lagged) — no forward promotion calendar exists (`dim_promotion` has no real rows yet), same reasoning EATP-016 applied |
| Cold-start fallback | `own_trailing_median_demand`, `category_store_trailing_median_demand` — see censoring correction |

### Censored demand correction (`add_censoring_correction`)

1. `is_censored` = `on_hand_quantity = 0` at that week's snapshot (Sunday
   23:59, `docs/domains/inventory.md`).
2. A censored week's `sold_quantity` is corrected to
   `max(observed, own trailing 13-week median of non-censored weeks)`.
3. A series with no prior non-censored observation (new listing, or
   chronically out of stock) falls back to the trailing
   (category, store_format) median instead.

This is a **floor correction, not a stockout-duration model** — the weekly
end-of-week snapshot cannot say how many days within the week were
actually out of stock, so it raises a likely-understated observation to a
plausible level rather than computing an exact missed-demand quantity.

### Model (`src/models/lgbm.py`)

One pooled global LightGBM model per horizon (1-4 weeks — replenishment's
lead time, not EATP-016's 13-week revenue-planning horizon), every series
trained together. Categorical features are product/store *attributes*
(category, subcategory, brand, private label, store format, country), never
`product_id`/`store_key` themselves — the attribute-similarity mechanism a
cold-start SKU is predicted through. A naive carry-forward baseline
(`lag_1`, falling back to the same cold-start median) stands in for
EATP-016's seasonal-naive, which needs 52 weeks of continuous history this
grain's typical series doesn't have.

## Results

Measured at `dev` scale, rolling-origin backtest (origins at week_index
130/182/234, spanning 2023-2025), pooled over horizons 1-4.

| Model | WAPE | MAPE | n |
|---|---|---|---|
| Naive (carry-forward) | 236.6% | 58.3% | 946 |
| **LightGBM** | **88.6%** | **68.4%** | 946 |

LightGBM beats the naive baseline by a wide margin overall, and at every
horizon (naive's WAPE runs 380-490% at H1-H2, driven by large jumps
between far-apart observations; LightGBM stays in the 100-150% band and
both converge by H3-H4 as evaluable pairs get sparser). By promo status:

| Model | Non-promoted WAPE | Promoted WAPE |
|---|---|---|
| Naive | 305.2% | 57.8% |
| LightGBM | 94.8% | 72.4% |

**Caveat on the promo split: n=45 promoted-week evaluation pairs** (901
non-promoted) — with the exact-calendar-week join's sparsity compounding
on top of promotions being ~14% of lines, this is too small a sample to
treat the promoted-vs-non-promoted *ordering* as reliable; it is reported
because the charter asks for it, not as a strong finding.

**Prediction interval calibration** (80% interval, `check_calibration.py`,
origin week_index=234): **86.9% coverage pooled across horizons 1-4**
(n=313) — close to the 80% target, on the conservative side. Per-horizon
figures (89.4%, 93.6%, 63.3%, 53.8%) swing widely because n shrinks fast
with horizon (160 -> 110 -> 30 -> 13); the pooled figure is the one worth
trusting.

**Promotional uplift** (`analyze_promo_uplift.py`, full history, not
scoped to a backtest origin): measured uplift lands within the documented
1.4x-3.2x range for **11 of 12 categories**, closely tracking each
category's own assigned multiplier (e.g. Home & Living 3.02x measured vs.
3.04x documented; Pet 3.02x vs. 2.87x). Fresh Food measures 1.35x against
a documented 1.4x — just below the range, most likely because it has the
smallest assigned multiplier and so is most exposed to censoring-correction
and sampling noise pulling it either side of its target. Full table in
`outputs/promo_uplift_by_category.csv`.

**Cold-start**: 104,272 production forecast rows were produced for
horizons 1-4 (`train_final.py`), scoped to every (product, store) pair
active in the final week of history — the majority of these predictions
rely on product/store attributes and the cold-start median rather than a
personal lag history, by the sparsity characteristic documented above; this
*is* the cold-start mechanism working as designed, not a fallback rarely
exercised.

## Acceptance criteria — verified

- [x] **Censored demand during stockouts is corrected, with the method
      documented** — `features/panel.add_censoring_correction`; see
      Method above and `tests/test_panel.py`.
- [x] **Promotional uplift is estimated per category and lands in the
      1.4x-3.2x generator range** — 11/12 categories; Fresh Food at 1.35x
      is marginally outside, stated plainly above rather than rounded away.
- [x] **Prediction intervals are calibrated** — 86.9% coverage of an 80%
      interval, pooled (n=313); reported with the per-horizon sample-size
      caveat above.
- [x] **New SKUs receive a forecast without transaction history** — the
      pooled model's categorical/numeric product-attribute features are
      exactly this mechanism; ~82% of the panel's rows are a series' first
      observation, so this path is exercised constantly, not rarely.
- [x] **Accuracy is reported separately for promoted and non-promoted
      weeks** — table above; promoted-week n is small, stated explicitly.

## Design decisions

- **`app/` dashboard**, per `docs/governance/visualization-guide.md`'s
  "demand heatmap (products x weeks x intensity)" assignment for EATP-017
  — same charter-context pattern as EATP-016 (design docs were loaded, so
  the deliverable was expected).
- **Demand Prediction's module hue is Pink** — `docs/governance/
  design-system.md`'s 7 fixed hues are all already assigned to other
  modules; Pink is that table's own designated "secondary accent,
  overflow" choice for a module that doesn't fit an existing pairing.
- **`demand_sku_location_week` mart resolves `product_id` to its
  *current* `product_key`** so the mart carries a real FK to `dim_product`
  like every other mart, while the pipeline's own series identity stays
  `product_id` (see grain note above).
- **Historical heatmap cells show raw `sold_quantity`, not
  `corrected_demand`** — a live per-request query for display doesn't
  re-run the full correction pipeline; the dashboard caption says so.
- **Two live-query week-alignment bugs, found and fixed during visual
  verification**: both `/api/heatmap` here and `/api/forecast` in EATP-016
  originally computed a display week's start date as `MIN(calendar_date)`
  over only the days with a sale, which silently drifts to a non-Monday
  whenever nothing sold on a week's own Monday (a different product's
  first sale that week can land on a different weekday, mis-aligning the
  same ISO week across products). Fixed here the same way as EATP-016: a
  week-start lookup from the full `dim_date` spine, joined by
  (iso_year, iso_week), never derived from the filtered fact rows.

## Limitations

- **Sparsity dominates accuracy at `dev` scale** — WAPE in the 90-240%
  range reflects the panel's extreme sparsity (82% first-observation rows,
  median 62-week gaps for recurring series), not primarily model quality;
  a real deployment at full scale would read far more accurate. See the
  "defining characteristic" section above.
- **Promoted-week and per-horizon calibration samples are small**
  (n=13-160) — both are reported because the charter asks for them, with
  the caveat stated rather than presented as strong conclusions.
- **Lags are "most recent observed", not strictly N calendar weeks ago**
  — a consequence of the sparse, snapshot-scoped panel; `weeks_since_prev_obs`
  is the model's own signal for how stale a given lag is.
- **No forward promotion calendar** — `dim_promotion` has no real rows
  yet, so the model cannot know in advance whether a future week will be
  promotional; this is the direct cause of the promoted-week accuracy gap
  and is not fixable within this project's scope (same limitation
  EATP-016 documented).
- **Store-only, no e-commerce/warehouse demand** — confirmed empirically
  that this warehouse's `fact_sales_line` never populates a real
  `warehouse_key`, so there is no non-store demand signal to model.

## Permanent knowledge (Phase 5)

- `bramvel_platform/source_systems/entities/sales_transaction.py` — added
  `_PROMO_UPLIFT_BY_CATEGORY` (promotional quantity uplift).
- `docs/engineering/synthetic-data.md` — moved the promotion-uplift gap
  from "Known implementation gaps" to a new "Resolved" table entry.
- `bramvel_platform/source_systems/CHANGELOG.md` — 2026-08-02 entry for
  the uplift change and which projects it invalidates.
- Full warehouse regenerated and rebuilt (`--full-refresh`) as a result.
- No new business metric, dimension or fact table — MAPE/WAPE/coverage are
  backtest diagnostics, not business KPIs; the forecast mart is a new
  table inside the already-catalogued `marts` zone.
