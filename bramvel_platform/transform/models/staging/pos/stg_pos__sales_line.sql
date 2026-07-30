-- Grain: one row per line, per transaction. Source amounts are in the
-- transaction's local currency; unit_price_eur is the EUR catalog reference
-- price. EUR line amounts are computed in core via the exchange rate.
--
-- source_net_sales_amount_local is passed through for audit only: it can
-- differ from gross - discount by a few cents (source-side floating point
-- noise). core derives the authoritative net_sales_amount_local as
-- gross - discount so the identity holds exactly, per warehouse.md.

select
    line_id,
    transaction_id,
    line_number,
    product_id,
    quantity as sold_quantity,
    unit_price_eur,
    gross_amount as gross_sales_amount_local,
    discount_amount as discount_amount_local,
    net_amount as source_net_sales_amount_local,
    tax_amount as tax_amount_local,
    is_promotional,
    _extracted_at,
    _source_system,
    _batch_id
from {{ source('raw', 'sales_line') }}
