{{ config(materialized='table') }}

-- Grain: one row per series (series_type, series_key), forecasted calendar
-- day, model. EATP-021 Operational Forecasting. Unlike this mart's sibling
-- models in this folder (EATP-015's own aggregations of `core`), this table
-- is the output of a Python ML pipeline (projects/EATP-021/src/), read via
-- read_parquet -- same precedent as EATP-016/017's forecast marts: dbt has
-- no facility to fit a model.
--
-- Three series_type values, each resolved to the dimension key its own
-- domain actually supports:
--   store_txn             no single store_key exists at this grain -- the
--                          series itself is a (country, store_format)
--                          aggregate, matching dim_department's own
--                          store_operations grouping (country_code,
--                          store_format), the finest grain a labour
--                          translation can be attributed at (see
--                          projects/EATP-021/README.md). series_country /
--                          series_attr carry the identity instead of a FK.
--   warehouse_throughput   warehouse_key, via dim_warehouse.warehouse_id.
--   service_case           geography_key, via dim_geography.country_code
--                          (dim_geography is built at country grain only --
--                          docs/catalogs/conformed-dimensions.md).
--
-- forecast_labour_hours is computed in the pipeline itself
-- (projects/EATP-021/src/labour.py), not recomputed here, so the
-- productivity-rate assumption stays in exactly one place.
--
-- Path is repo-root-relative, same convention as EATP-016/017's forecast
-- marts: every documented `dbt build` in this repository runs from the
-- repo root.

with forecast as (
    select * from read_parquet('projects/EATP-021/outputs/forecast_output.parquet')
),

warehouse as (
    select warehouse_id, warehouse_key
    from {{ ref('dim_warehouse') }}
    where is_current
),

geography as (
    select country_code, geography_key
    from {{ ref('dim_geography') }}
)

select
    f.series_type,
    f.series_key,
    f.series_country,
    f.series_attr,
    cast(strftime(f.calendar_date, '%Y%m%d') as integer) as calendar_date_key,
    f.horizon_days,
    f.model_name,
    case when f.series_type = 'warehouse_throughput' then w.warehouse_key end as warehouse_key,
    case when f.series_type = 'service_case' then g.geography_key end as geography_key,
    f.forecast_volume,
    f.forecast_lower,
    f.forecast_upper,
    f.forecast_labour_hours,
    f.generated_at
from forecast f
left join warehouse w
    on f.series_type = 'warehouse_throughput' and f.series_key = w.warehouse_id
left join geography g
    on f.series_type = 'service_case' and f.series_key = g.country_code
