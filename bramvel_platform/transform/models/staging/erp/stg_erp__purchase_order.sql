-- Grain: one row per purchase order header.

select
    po_id,
    order_date,
    supplier_id,
    warehouse_id,
    buyer_employee_id,
    currency_code,
    _extracted_at,
    _source_system,
    _batch_id
from {{ source('raw', 'purchase_order') }}
