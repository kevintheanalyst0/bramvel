-- Grain: one row per receipt or order, store and e-commerce channels alike.

select
    transaction_id,
    transaction_date,
    channel,
    store_id,
    customer_id,
    country_code,
    currency_code,
    _extracted_at,
    _source_system,
    _batch_id
from {{ source('raw', 'sales_transaction') }}
