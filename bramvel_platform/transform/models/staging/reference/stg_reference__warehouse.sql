-- Grain: one row per warehouse. Single extract, same bootstrap note as store.

select
    warehouse_id,
    warehouse_type,
    country_code,
    _extracted_at,
    _source_system,
    _batch_id
from {{ source('raw', 'warehouse') }}
