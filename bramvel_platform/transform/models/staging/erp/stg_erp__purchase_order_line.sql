-- Grain: one row per PO line, updated in place through its lifecycle
-- (status: OPEN -> RECEIVED / CANCELLED). Feeds the accumulating snapshot fact.

select
    po_line_id,
    po_id,
    line_number,
    product_id,
    ordered_quantity,
    unit_cost_eur,
    promised_date,
    status,
    _extracted_at,
    _source_system,
    _batch_id
from {{ source('raw', 'purchase_order_line') }}
