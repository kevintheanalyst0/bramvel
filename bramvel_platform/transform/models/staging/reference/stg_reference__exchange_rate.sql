-- Grain: one row per currency, per month (source publishes a monthly rate,
-- not daily — see fact_sales_line currency conversion note in schema.yml).

select
    currency_code,
    snapshot_date,
    rate_to_eur,
    _extracted_at,
    _source_system,
    _batch_id
from {{ source('raw', 'exchange_rate') }}
