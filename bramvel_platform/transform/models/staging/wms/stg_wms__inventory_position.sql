-- Grain: one row per SKU, per location — the opening stock position at
-- history start. location_id resolves to a store or a warehouse depending
-- on location_type, resolved in core.

select
    product_id,
    location_id,
    location_type,
    location_subtype,
    standard_cost_eur,
    on_hand_quantity,
    position_date,
    _extracted_at,
    _source_system,
    _batch_id
from {{ source('raw', 'inventory_position') }}
