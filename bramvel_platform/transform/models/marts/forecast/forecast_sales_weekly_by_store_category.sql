{{ config(materialized='table') }}

-- Grain: one row per store, product category, forecasted ISO week, model.
-- EATP-016 Sales Forecasting. Unlike every other mart in this repository,
-- this table is not a SQL aggregation of `core` -- it is the output of a
-- Python ML pipeline (projects/EATP-016/src/), which trains the winning
-- model (chosen by the rolling-origin backtest, see
-- projects/EATP-016/README.md) on the full history and forecasts 13 weeks
-- ahead per store-category series. dbt-duckdb reads that output directly
-- via read_parquet rather than re-implementing a model fit in SQL, which
-- dbt has no facility for.
--
-- `docs/architecture/platform.md`'s "Consumers read core and mart_* only"
-- still holds: the dashboard reads this table, never the parquet file
-- directly. Regenerating requires the pipeline to have run first (see
-- projects/EATP-016/README.md's "How to run"), same precondition every
-- other mart already has on its own upstream `core` tables having been
-- built.
--
-- Path is repo-root-relative: every documented `dbt build` invocation in
-- this repository runs from the repo root (see any projects/EATP-0XX/
-- README.md's "How to run").

with forecast as (
    select * from read_parquet('projects/EATP-016/outputs/forecast_output.parquet')
)

select
    store_key,
    category,
    cast(strftime(week_start_date, '%Y%m%d') as integer) as week_start_date_key,
    horizon_weeks,
    model_name,
    forecast_net_sales_amount_eur,
    forecast_lower_eur,
    forecast_upper_eur,
    generated_at
from forecast
