{{ config(materialized='table') }}

-- Grain: one row per SKU, store, forecasted ISO week, model.
-- EATP-017 Demand Prediction. Same precedent as this mart's sibling
-- forecast_sales_weekly_by_store_category.sql (EATP-016): output of a
-- Python ML pipeline (projects/EATP-017/src/), read via read_parquet, not
-- a SQL aggregation of `core` -- dbt has no facility to fit a model.
--
-- product_id is the pipeline's own series identity (stable across a
-- product's Type-2 version history -- see projects/EATP-017/src/features/
-- panel.py's module docstring on why product_id, not product_key, is the
-- grouping key), resolved back to its *current* product_key here so this
-- mart carries a real FK like every other one.
--
-- Path is repo-root-relative, same convention as
-- forecast_sales_weekly_by_store_category.sql: every documented
-- `dbt build` in this repository runs from the repo root.

with forecast as (
    select * from read_parquet('projects/EATP-017/outputs/forecast_output.parquet')
),

current_product as (
    select product_id, product_key
    from {{ ref('dim_product') }}
    where is_current
)

select
    cp.product_key,
    f.product_id,
    f.store_key,
    cast(strftime(f.week_start_date, '%Y%m%d') as integer) as week_start_date_key,
    f.horizon_weeks,
    f.model_name,
    f.forecast_demand_units,
    f.forecast_lower_units,
    f.forecast_upper_units,
    f.generated_at
from forecast f
inner join current_product cp on f.product_id = cp.product_id
