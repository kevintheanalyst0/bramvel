-- Grain: one row per returned line.

select
    return_id,
    original_sales_line_id,
    original_transaction_id,
    product_id,
    customer_id,
    channel,
    return_date,
    quantity_returned,
    refund_amount,
    return_reason,
    disposition,
    _extracted_at,
    _source_system,
    _batch_id
from {{ source('raw', 'return') }}
