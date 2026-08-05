# EATP-021 — Operational Forecasting

| | |
|---|---|
| Charter | `roadmap/charters/EATP-021.md` |
| Status | See `roadmap/ROADMAP.md` |
| Depends on | EATP-015 (`Done`) |

## Objective

Forecast operational volumes — store transactions, warehouse throughput and
service cases — at daily grain, 42-day horizon, with a documented baseline,
honest rolling-origin backtesting, an explicit labour translation and a
stated intraday distribution, at `dev` scale (docs/business/parameters.md).

## How to run

```bash
cd ~/bramvel
uv sync

# Warehouse must already be built (EATP-001), at dev scale.
export DBT_PROFILES_DIR=bramvel_platform/transform
export DUCKDB_PATH=bramvel_platform/warehouse/bramvel.duckdb

# 1. Rolling-origin backtest across the full history (8 origins x 42
#    horizons x 2 models). Writes outputs/backtest_results.parquet,
#    outputs/backtest_summary.csv.
uv run python projects/EATP-021/src/run_backtest.py

# 2. Train LightGBM (the winning model -- see Results below) on the full
#    history and produce the 42-day-ahead forecast, with labour hours
#    already attached. Writes outputs/forecast_output.parquet.
uv run python projects/EATP-021/src/train_final.py

# 3. Build the mart.
uv run dbt build --project-dir bramvel_platform/transform --select marts.operations.volume_forecast

# 4. Serve the dashboard (reads `core` and `mart_operations` live on every
#    request; outputs/backtest_summary.csv powers the Backtest Accuracy tab).
uv run uvicorn app.main:app --app-dir projects/EATP-021 --port 8021
# -> http://localhost:8021
```

`uv run pytest projects/EATP-021 -q` runs this project's own tests, scoped
per `docs/governance/standards.md`'s safe invocation pattern. Tests that
need the built mart skip cleanly (not fail) if steps 1-3 haven't run yet.

## Method

### Three streams, one shared daily panel

| series_type | series_key | Source | volume |
|---|---|---|---|
| `store_txn` | `{country_code}_{store_format}` | `core.fact_sales_transaction`, channel = Store, real stores only | transaction count |
| `warehouse_throughput` | `warehouse_id` | `core.fact_shipment`, dispatch date, real warehouses only | shipment count |
| `service_case` | `country_code` | `core.fact_service_case`, opened date | case count |

18 (6 countries x 3 formats) + 22 (8 DC + 14 regional warehouses) + 6
countries = **46 daily series**, zero-filled across every calendar day
2021-01-01 through 2025-12-31 (`projects/EATP-021/src/features/panel.py`).

Store transactions are grouped by (country, store_format) rather than by
individual store: `dim_department`'s 86 `store_operations` departments are
themselves grouped by (country_code, store_format) —
`bramvel_platform/source_systems/entities/department.py` — not one
department per store, so this is the finest grain a labour translation can
actually be attributed at.

### Features (`src/features/panel.py`)

| Feature | What |
|---|---|
| Calendar | `day_of_week_iso`, `month`, `is_weekend`, `is_december`, `is_august`, `dow_sin`/`cos`, `month_sin`/`cos` — of both the origin day and, separately, the target day (pure date arithmetic, valid at any horizon) |
| Holiday | `is_holiday` (origin) / `target_is_holiday` — from `src/holidays.py`'s hand-built national calendar (see below), joined by (country, date), not a per-row expression |
| Trend | `day_index`, a sequential day counter from `HISTORY_START` |
| Lags | 1, 7, 14, 28, 42, 365 days |
| Rolling means | 7 and 28 days, shifted so the origin's own day is excluded |
| Series identity | `series_type_idx`, `series_key_idx`, `series_attr_idx` (store_format / warehouse_type) — native LightGBM categoricals, the mechanism that lets one pooled model cover all three heterogeneous streams |

Every feature is shifted so the value attached to origin day `t` only uses
actuals from `day <= t` — verified in `tests/test_panel.py`, same governing
rule as EATP-016/017.

### Models

| Model | What |
|---|---|
| **Seasonal naive (baseline)** | The most recent day matching the target's weekday — `src/models/baseline.py` |
| **LightGBM** | Direct multi-horizon: one *global* model per horizon (1..42), all 46 series pooled, series identity as native categoricals. Direct rather than recursive so a horizon-1 error can never compound into horizon-42 (`src/models/lgbm.py`) |

**No Holt-Winters this time** (EATP-016/017 both included it as a third
candidate). This project pools three *heterogeneous* fact tables into one
panel, not one homogeneous grain — an independent per-series Holt-Winters
fit would need to run 46 times regardless, and EATP-016/017 already
established, twice, that LightGBM beats it on WAPE every time. Repeating it
here would mostly cost compute, not add a real chance of a different
winner — a documented engineering-judgement call, made in Phase 2 before
the build started.

### Backtest (`src/backtest/rolling_origin.py`)

Rolling origin, never a random split: each origin trains only on data up to
that point and evaluates on the 42 days strictly after it. Origins are
spaced 26 weeks (182 days) apart — the same cadence EATP-016 used — starting
at day 365 (one full seasonal cycle, so weekly *and* annual seasonality both
have a chance to be learned before the first origin) and stopping once 42
days of actuals are no longer available: **8 origins**, spanning
2022-2025 (four of the five years of history).

## Results

Measured at `dev` scale (docs/business/parameters.md), pooled across all 8
backtest origins, 46 series and 42 horizons (n=15,456 per model).

| Model | WAPE | MAPE |
|---|---|---|
| Seasonal naive (baseline) | 34.7% | 65.6% |
| **LightGBM** | **22.5%** | **43.3%** |

**LightGBM wins and beats the baseline on WAPE** — a 35% relative
reduction (0.225 vs. 0.347) — in *every* stream and at *every* horizon
checkpoint (dashboard's Backtest Accuracy tab, or `outputs/backtest_summary.csv`):

| Stream | Seasonal naive WAPE | LightGBM WAPE |
|---|---|---|
| Store transactions | 29.6% | 18.7% |
| Warehouse throughput | 61.6% | 42.9% |
| Service cases | 121.0% | 88.8% |

Service cases run the highest WAPE of the three streams — expected at
`dev` scale, where a single country's daily case count is a small integer
(Poisson-like), so relative error is naturally amplified (see Limitations).
LightGBM's WAPE holds in a tight 17-25% band from horizon 1 through 42 with
no meaningful degradation, unlike the baseline's noisier 28-38% band across
the same range — the accuracy gap does not close as the horizon lengthens.

`projects/EATP-021/src/train_final.py` trained LightGBM on the full
history (through 2025-12-31) and produced the production forecast:
**1,932 rows** (46 series x 42 days) in
`mart_operations.volume_forecast`, with an 80% confidence interval from two
additional LightGBM quantile models per horizon, clipped so the band always
contains the point forecast.

## Labour translation (`src/labour.py`)

`forecast_volume / productivity_rate = forecast_labour_hours`. The rate is
a **stated assumption**, not derived from `fact_employee_snapshot`:
`bramvel_platform/semantic/registry/hr.yaml` already marks
`full_time_equivalent` `status: blocked` (the table has no `fte_ratio`
column, only `employment_type`, and turning that into a ratio would mean
inventing a business figure). Backing a productivity rate out of headcount
would hit exactly the same wall one step later — so the rates below are
declared outright instead, sourced from general retail/logistics/
contact-centre staffing benchmarks, not from this warehouse's own data:

| Series | Productivity rate |
|---|---|
| Store transactions — Hyper | 25 transactions / labour-hour |
| Store transactions — Market | 20 transactions / labour-hour |
| Store transactions — Express | 30 transactions / labour-hour |
| Warehouse throughput — Distribution centre | 4 shipments / labour-hour |
| Warehouse throughput — Regional warehouse | 6 shipments / labour-hour |
| Service cases | 2.5 cases / agent-hour |

## Intraday distribution (`src/intraday.py`)

**A documented implementation choice, not fitted from data.**
`core.fact_sales_transaction` (and its source, `stg_pos__sales_transaction`
/ the raw `sales_transaction` extract) carries only `transaction_date` — a
calendar day, never a time-of-day; confirmed directly against the generator
(`sales_transaction.py` never draws an hour, and the raw file's
`_extracted_at` is the ETL run's own timestamp, not a transaction time).
There is therefore no generator timestamp this curve could be validated
against — the charter's original acceptance criterion assumed one existed;
reworded before the build started (see git log) once this was found. The
curve itself is a standard physical-retail hourly traffic shape (ramp-up,
lunchtime peak, heavier evening peak), tilted per store format (Express
skews toward the two commute/top-up peaks; Hyper skews toward the
mid-afternoon/evening "planned big shop" window).

## Public holidays (`src/holidays.py`)

Also a documented implementation choice: no approved dependency in
`docs/governance/stack.md` provides a holiday calendar, so this project
hand-builds one for the 6 countries — fixed dates plus the handful that
move with Easter (computed via the standard Anonymous Gregorian algorithm,
not hand-typed per year). It is **not exhaustive** — regional/local
holidays and Colombia's "Ley Emiliani" Monday-shifting rule are both left
out. See Limitations for why this calendar is a feature the model receives,
not a pattern already present in the synthetic data.

## Acceptance criteria — verified

- [x] **Daily volume forecast beats a seasonal naive baseline on WAPE** — 22.5% vs. 34.7%, in every stream and at every horizon checkpoint. See Results.
- [x] **Weekly and annual seasonality patterns are recovered and reported** — dashboard's Seasonality & Intraday tab, `/api/seasonality`, computed live from actuals per series (day-of-week and month-of-year index); recovers the Saturday peak and December uplift `docs/engineering/synthetic-data.md` documents.
- [x] **Labour translation states its productivity assumptions explicitly** — table above; `src/labour.py`'s module docstring explains why these are stated, not derived.
- [x] **Intraday distribution is a documented hourly curve** (charter reworded before build) — `src/intraday.py`; dashboard's Seasonality & Intraday tab.
- [x] **Public holidays per country are handled, not treated as ordinary days** — `is_holiday`/`target_is_holiday` features in every model, from `src/holidays.py`'s calendar.

## Design decisions

- **Charter fixed before the build started.** Two acceptance criteria
  assumed data that doesn't exist in this warehouse (a transaction
  timestamp; a per-day holiday effect in the generator) — found during
  Phase 2, the charter was reworded in its own commit before any code was
  written, per `roadmap/ROADMAP.md`'s "changing scope means editing the
  charter... before work resumes."
- **`app/` dashboard added to the charter**, same precedent as EATP-016:
  `docs/governance/visualization-guide.md` assigns EATP-021 a Gantt chart
  (capacity/planning), and the charter already loaded `design-system.md`
  and `visualization-guide.md`.
- **Store transactions forecast at (country, store_format) grain, not per
  store.** `dim_department`'s own store_operations grouping is (country,
  format), not one row per store — the finest grain the labour translation
  could actually be attributed to a real department at.
- **No Holt-Winters candidate** — see Method above.
- **`volume_forecast` mart reads a Python pipeline's output, not `core`.**
  Same precedent as EATP-016/017's forecast marts: `read_parquet()` over
  `projects/EATP-021/outputs/forecast_output.parquet`, since dbt has no
  facility to fit a model.
- **`forecast_labour_hours` is computed once, in the pipeline
  (`train_final.py`), not recomputed in SQL** — keeps the productivity-rate
  assumption in exactly one place (`src/labour.py`).

## Limitations

- **Service cases run the highest WAPE (88.8%) of the three streams** —
  `dev` scale means a single country's daily case count is a small integer;
  the same absolute miss reads as a much larger relative error than it
  would on store transactions' larger counts. `docs/business/parameters.md`'s
  scaling rule keeps this expected, not a modelling failure — a real
  deployment at full scale would read far more accurate.
- **The intraday curve and the holiday calendar are both stated
  assumptions the underlying synthetic data does not itself contain.**
  `docs/engineering/synthetic-data.md` documents weekly and Dec/Aug annual
  seasonality in the generator, but no per-day holiday effect and no
  time-of-day distribution at all — so both features give the model
  something to learn *if* a real deployment's data has that pattern, not
  proof this `dev`-scale dataset already exhibits it.
- **Labour productivity rates are general benchmarks, not measured from
  this business.** Stated explicitly per the charter's own acceptance
  criterion, not derived from `fact_employee_snapshot` (`full_time_equivalent`
  is `status: blocked` in the semantic registry — see `src/labour.py`'s
  header for why deriving one would repeat that same problem).
- **`outputs/feature_panel.parquet`, `backtest_results.parquet` and
  `forecast_output.parquet` are gitignored build artefacts**, not
  committed — `dbt build --select marts.operations.volume_forecast`
  requires step 2 above to have produced `forecast_output.parquet` first.

## Permanent knowledge (Phase 5)

- `roadmap/charters/EATP-021.md` — reworded the intraday and holiday
  acceptance criteria to match data reality (found in Phase 2, fixed before
  build); added the `app/` deliverable row.
- No new business metric, dimension or fact table — MAPE/WAPE are backtest
  accuracy metrics, not business KPIs; the forecast mart is a new table
  inside the already-catalogued `marts` zone. `docs/governance/stack.md`
  unchanged — no new dependency (the holiday calendar is hand-built, not a
  new package).
