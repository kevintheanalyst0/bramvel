-- Grain: one row per currency.

select
    currency_code,
    currency_name,
    is_reporting_currency,
    _extracted_at,
    _source_system,
    _batch_id
from {{ source('raw', 'currency') }}
