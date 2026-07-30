-- Grain: one row per SKU, per location, per week.

select
    snapshot_id,
    snapshot_date,
    product_id,
    location_id,
    on_hand_quantity,
    _extracted_at,
    _source_system,
    _batch_id
from {{ source('raw', 'inventory_snapshot') }}
