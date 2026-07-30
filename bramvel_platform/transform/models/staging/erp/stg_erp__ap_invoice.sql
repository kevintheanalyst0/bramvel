-- Grain: one row per supplier invoice, updated in place (OPEN -> PAID).

select
    invoice_id,
    supplier_id,
    invoice_date,
    due_date,
    amount_eur,
    payment_status,
    payment_date,
    _extracted_at,
    _source_system,
    _batch_id
from {{ source('raw', 'ap_invoice') }}
