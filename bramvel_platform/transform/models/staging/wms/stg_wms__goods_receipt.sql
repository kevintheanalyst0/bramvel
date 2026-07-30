-- Grain: one row per received PO line.

select
    receipt_id,
    po_line_id,
    warehouse_id,
    receipt_date,
    received_quantity,
    _extracted_at,
    _source_system,
    _batch_id
from {{ source('raw', 'goods_receipt') }}
