-- Grain: one row per shipment leg.

select
    shipment_id,
    parent_shipment_id,
    leg_number,
    transaction_id,
    origin_type,
    origin_id,
    destination_type,
    destination_id,
    carrier_id,
    dispatch_date,
    promised_delivery_date,
    actual_delivery_date,
    status,
    weight_kg,
    freight_cost_eur,
    is_complete,
    is_undamaged,
    _extracted_at,
    _source_system,
    _batch_id
from {{ source('raw', 'shipment') }}
