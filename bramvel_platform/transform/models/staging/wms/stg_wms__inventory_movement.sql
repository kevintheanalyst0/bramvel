-- Grain: one row per stock movement.

select
    movement_id,
    movement_date,
    movement_type,
    product_id,
    location_id,
    quantity,
    _extracted_at,
    _source_system,
    _batch_id
from {{ source('raw', 'inventory_movement') }}
