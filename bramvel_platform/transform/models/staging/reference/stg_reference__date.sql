-- Grain: one row per calendar day.

select
    date_key,
    date as calendar_date,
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
    _extracted_at,
    _source_system,
    _batch_id
from {{ source('raw', 'date') }}
