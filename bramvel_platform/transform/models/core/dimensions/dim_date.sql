-- Grain: one row per calendar day, 2020-01-01 to 2029-12-31.
-- Type 1. Generated as a full calendar spine (dbt_utils.date_spine), not
-- sourced from stg_reference__date: the source system only carries the
-- 2021-2025 history window, but a date dimension conventionally spans past
-- and future years regardless of fact history. Calendar arithmetic is not a
-- business figure, so generating it does not violate the "never invent a
-- number" rule.

with spine as (
    {{ dbt_utils.date_spine(
        datepart="day",
        start_date="cast('2020-01-01' as date)",
        end_date="cast('2030-01-01' as date)"
    ) }}
),

calendar as (
    select cast(date_day as date) as calendar_date
    from spine
),

enriched as (
    select
        cast(strftime(calendar_date, '%Y%m%d') as integer) as date_key,
        strftime(calendar_date, '%Y-%m-%d') as date_id,
        calendar_date,
        extract(year from calendar_date) as year,
        extract(quarter from calendar_date) as quarter,
        extract(month from calendar_date) as month,
        strftime(calendar_date, '%B') as month_name,
        extract(day from calendar_date) as day,
        isodow(calendar_date) as day_of_week_iso,
        strftime(calendar_date, '%A') as day_name,
        isodow(calendar_date) in (6, 7) as is_weekend,
        isoyear(calendar_date) as iso_year,
        weekofyear(calendar_date) as iso_week,
        extract(year from calendar_date) as fiscal_year
    from calendar
)

select
    date_key,
    date_id,
    calendar_date,
    year,
    quarter,
    month,
    month_name,
    day,
    day_of_week_iso,
    day_name,
    is_weekend,
    iso_year,
    iso_week,
    fiscal_year,
    false as is_inferred,
    current_timestamp as loaded_at,
    'generated' as source_system
from enriched

union all

select
    key as date_key,
    label as date_id,
    null as calendar_date,
    null as year,
    null as quarter,
    null as month,
    null as month_name,
    null as day,
    null as day_of_week_iso,
    null as day_name,
    null as is_weekend,
    null as iso_year,
    null as iso_week,
    null as fiscal_year,
    false as is_inferred,
    current_timestamp as loaded_at,
    'system' as source_system
from (select -1 as key, 'Unknown' as label union all select -2, 'Not Applicable')
