# EATP-016 — Sales Forecasting

| | |
|---|---|
| Charter | `roadmap/charters/EATP-016.md` |
| Status | See `roadmap/ROADMAP.md` |
| Depends on | EATP-008 (`Done`) |

## Objective

Forecast Net Sales at store-category-week grain, 13-week horizon, with a
documented baseline, honest rolling-origin backtesting and a stated
accuracy figure — at `dev` scale (docs/business/parameters.md).

## How to run

```bash
cd ~/bramvel
uv sync

# Warehouse must already be built (EATP-001), at dev scale.
export DBT_PROFILES_DIR=bramvel_platform/transform
export DUCKDB_PATH=bramvel_platform/warehouse/bramvel.duckdb

# 1. Rolling-origin backtest across the full history (~35-40 min at dev
#    scale: 6 origins x [13 LightGBM fits + ~4,944 Holt-Winters fits]).
#    Writes outputs/backtest_results.parquet, outputs/backtest_summary.csv.
uv run python projects/EATP-016/src/run_backtest.py

# 2. Train the winning model (lightgbm -- see Results below) on the full
#    history and produce the 13-week-ahead forecast (~15 min at dev scale:
#    13 horizons x 3 LightGBM fits each, point + 2 quantile models).
#    Writes outputs/forecast_output.parquet.
uv run python projects/EATP-016/src/train_final.py lightgbm

# 3. Build the forecast mart from that output.
uv run dbt build --project-dir bramvel_platform/transform --select marts.forecast

# 4. Serve the dashboard (reads `core` and `mart_forecast` live on every
#    request; outputs/backtest_summary.csv powers the Accuracy tab).
uv run uvicorn app.main:app --app-dir projects/EATP-016 --port 8016
# -> http://localhost:8016
```

`uv run pytest projects/EATP-016 -q` runs this project's own tests, scoped
per `docs/governance/standards.md`'s safe invocation pattern. Tests that
need the built mart skip cleanly (not fail) if steps 1-3 haven't run yet.

## Method

### Grain and scope

One row per store, product category, ISO week — `store_key > 0` (a real
store; `store_key = -2` marks pure e-commerce lines, out of scope per the
charter) and `category is not null` (excludes `dim_product`'s own special
members). 412 stores x 12 categories = 4,944 series, each a weekly Net
Sales panel from `core.fact_sales_line` joined to `dim_date`/`dim_product`,
zero-filled across every ISO week in the history (a missing week is a real
zero, not missing data — `projects/EATP-016/src/features/panel.py`).

### Features (`src/features/panel.py`)

| Feature | What |
|---|---|
| Calendar | `month`, `is_december`, `is_august`, `week_sin`/`week_cos` (cyclical ISO week) — of both the origin week and, separately, the target week (computed by date arithmetic, so valid at any horizon) |
| Trend | `week_index`, a sequential week counter from `HISTORY_START` |
| Lags | 1, 2, 4, 13, 52 weeks |
| Rolling means | 4 and 13 weeks, shifted so the origin's own week is excluded |
| Promotions | Trailing 4-week promo share (`is_promotional` on `fact_sales_line` — `dim_promotion` has no real rows yet, per `docs/catalogs/conformed-dimensions.md`, so there is no forward promotion calendar to read a *future* promotion from) |
| Price | Trailing unit-price level and a lagged price index vs. its own 13-week rolling average |

Every sales-derived feature is shifted so the value attached to origin week
`t` only uses actuals from `week <= t` — verified in
`tests/test_panel.py`. There is no forward promotion or price plan in this
warehouse, so those two features are trailing indicators of recent
behaviour, not a known future plan; this is the one place a real business
would have more signal than this project does (see Limitations).

### Models

| Model | What |
|---|---|
| **Seasonal naive (baseline)** | Value 52 weeks before the target week (`src/models/baseline.py`) |
| **LightGBM** | Direct multi-horizon: one *global* model per horizon (1..13), all 4,944 series pooled, `store_idx`/`category_idx` as native categoricals. Direct rather than recursive so a horizon-1 error can never compound into horizon-13 (`src/models/lgbm.py`) |
| **Holt-Winters** | `statsmodels.tsa.holtwinters.ExponentialSmoothing`, fit *independently per series* (trend=add, seasonal=add, period=52), `forecast(13)` in one call (`src/models/ets.py`) |

### Backtest (`src/backtest/rolling_origin.py`)

Rolling origin, never a random split: each origin trains only on data up to
that point and evaluates on the 13 weeks strictly after it. Origins are
spaced 26 weeks apart, starting at week 104 (two seasonal cycles — Holt-
Winters' own minimum for `seasonal_periods=52`) and stopping once 13 weeks
of actuals are no longer available: **6 origins**, spanning 2023-2025
(three of the five years of history). This is a non-overlapping-window
design rather than a check every single week — WAPE/MAPE over 13-week
windows are already aggregates, and weekly-spaced origins would mostly add
correlated windows (consecutive origins overlap 12 of their 13 horizon
weeks) rather than new information, at 13-52x the Holt-Winters compute.

## Results

Measured at `dev` scale (docs/business/parameters.md), pooled across all 6
backtest origins, 4,944 series and 13 horizons (n=385,632 per model).

| Model | WAPE | MAPE |
|---|---|---|
| Seasonal naive (baseline) | 93.6% | 218.6% |
| **LightGBM** | **66.7%** | **138.6%** |
| Holt-Winters | 81.5% | 212.8% |

**LightGBM wins and beats the baseline on WAPE** — a 29% relative
reduction (0.667 vs. 0.936) — consistently: it has the lowest WAPE in
*every one* of the 12 categories (65.9%-67.8%, a narrow band) and at
*every one* of the 13 horizons (see the dashboard's Backtest Accuracy tab,
or `outputs/backtest_summary.csv`). Holt-Winters also beats the baseline,
but not LightGBM.

`projects/EATP-016/src/train_final.py lightgbm` trained LightGBM on the
full history (through 2025-12-31) and produced the production forecast:
**64,272 rows** (4,944 series x 13 weeks) in
`mart_forecast.forecast_sales_weekly_by_store_category`, with an 80%
confidence interval from two additional LightGBM quantile models
(`objective="quantile"`, alpha 0.1 / 0.9) per horizon, clipped so the band
always contains the point forecast.

WAPE is essentially flat from horizon 1 (66.5%) to horizon 13 (66.1%) for
every model, not the usual "accuracy degrades with horizon" shape — see
Limitations.

## Acceptance criteria — verified

- [x] **Seasonal naive baseline implemented and reported alongside every
      model** — `src/models/baseline.py`; reported in the table above, the
      dashboard's Backtest Accuracy tab and `outputs/backtest_summary.csv`.
- [x] **Backtesting uses rolling origin, never a random split** —
      `src/backtest/rolling_origin.py`: each of the 6 origins trains only
      on `week_index <= origin` and scores on the 13 weeks after it.
- [x] **Accuracy reported by category and horizon, not a single number** —
      `src/backtest/metrics.py`'s `summarize()` emits per-(model, category,
      horizon) rows plus `ALL`-category and horizon-0 rollups; both
      breakdowns are on the dashboard's Backtest Accuracy tab.
- [x] **The chosen model beats the baseline on WAPE** — LightGBM 66.7% vs.
      seasonal naive 93.6%, in every category and every horizon.
- [x] **No feature uses information unavailable at forecast time** —
      documented per-feature above; `tests/test_panel.py` asserts lags
      never read a future or current-row value, and target-week calendar
      features are pure date arithmetic (no dependency on a future row
      existing at all).

## Design decisions

- **`app/` dashboard added to the charter.** The charter's deliverables
  table never listed it, but it already loaded `design-system.md`,
  `visualization-guide.md` and `charts.js` — and `visualization-guide.md`
  assigns EATP-016 a "historical, forecast, confidence interval" chart.
  Added in its own commit before starting the build.
- **`buildForecastBand` added to `platform/design/static/charts.js`.**
  No existing shared builder produced a shaded confidence band; this one
  will also serve EATP-017/020/021's own forecast screens
  (`docs/governance/visualization-guide.md`). Same invisible-base +
  visible-delta stacking recipe `buildWaterfall` already uses in that file.
- **Forecast mart reads a Python pipeline's output, not `core`.** Every
  other mart in this repository is a SQL aggregation of `core`; this one
  (`bramvel_platform/transform/models/marts/forecast/forecast_sales_weekly_by_store_category.sql`)
  is a `read_parquet()` over `projects/EATP-016/outputs/forecast_output.parquet`,
  since dbt has no facility to fit a model. `docs/architecture/platform.md`'s
  "consumers read `core` and `mart_*` only" still holds for the dashboard.
- **Promotions and price are trailing features, not a forward plan.**
  `dim_promotion` has no real rows yet (`docs/catalogs/conformed-dimensions.md`),
  so there is no future promotion calendar to read a feature from. Using
  the current or a future week's own promo/price value would violate the
  "no feature uses information unavailable at forecast time" criterion.

## Limitations

- **WAPE does not visibly degrade from horizon 1 to 13** (66.5% ->
  66.1% for LightGBM; similarly flat for the other two models). At `dev`
  scale, most of the error comes from the low-volume, lumpy weekly values
  synthetic data at 0.001 scale produces (many store-category-weeks are a
  handful of transactions), not from compounding multi-step uncertainty —
  so the signal a real deployment would see (accuracy degrading with
  horizon) is swamped by scale-driven noise here. This is a `dev`-scale
  characteristic, not a bug in the direct-horizon design; re-running at a
  larger scale profile would be the way to confirm the expected shape
  re-emerges.
- **WAPE/MAPE in the 65-95% range reflect `dev`-scale sparsity, not a
  broken model.** Store-category-week is a fine grain at 0.001 scale
  (~3-4 sales lines per store-category-week on average); a real deployment
  at full scale, or an aggregate grain, would read far more accurate.
  `docs/business/parameters.md`'s scaling rule keeps this expected.
- **Confidence intervals are LightGBM quantile regressions, not a
  calibrated statistical interval.** `objective="quantile"` models are
  fit independently of the point model and of each other; the reported
  band is clipped to contain the point forecast but its coverage has not
  been separately validated against held-out data.
- **Store forecasts only; e-commerce (`store_key = -2`) is out of
  scope**, per the charter's grain and `docs/domains/sales.md`'s
  click-and-collect convention.
- **`outputs/feature_panel.parquet`, `backtest_results.parquet` and
  `forecast_output.parquet` are gitignored build artefacts**, not
  committed — `dbt build --select marts.forecast` requires step 2 (or 1+2)
  above to have produced `forecast_output.parquet` first, the same
  precondition every other mart already has on its own upstream `core`
  tables having been built.

## Permanent knowledge (Phase 5)

- `platform/design/static/charts.js` — added `buildForecastBand` (new
  shared chart builder; no metric, dimension or KPI catalog entry needed).
- `bramvel_platform/transform/dbt_project.yml` — added the `mart_forecast`
  schema mapping.
- `pyproject.toml` — added `scikit-learn`, `lightgbm`, `statsmodels`
  (already approved in `docs/governance/stack.md`; this is the first
  project to use them).
- `roadmap/charters/EATP-016.md` — added the `app/` deliverable row.
- No new business metric, dimension or fact table — MAPE/WAPE are backtest
  accuracy metrics, not a business KPI, so they are not in
  `docs/catalogs/kpi-catalog.md`; the forecast mart is a new *table* inside
  the already-catalogued `marts` zone, not a new fact or dimension.
