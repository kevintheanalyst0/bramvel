-- Grain: one row per store. Single extract — source does not track store
-- attribute history, so dim_store bootstraps as version 1 for every store.

select
    store_id,
    store_format,
    country_code,
    opened_year,
    _extracted_at,
    _source_system,
    _batch_id
from {{ source('raw', 'store') }}
