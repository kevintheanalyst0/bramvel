{{
    config(
        materialized='incremental',
        unique_key='goods_receipt_key',
        incremental_strategy='delete+insert'
    )
}}

-- Grain: one row per received PO line. Product, supplier and currency come
-- from the parent PO line/header — a goods receipt on its own carries only
-- warehouse, date and quantity.

with receipts as (
    select
        gr.receipt_id,
        gr.po_line_id,
        gr.warehouse_id,
        gr.receipt_date,
        gr.received_quantity,
        pol.product_id,
        pol.unit_cost_eur,
        po.supplier_id,
        po.currency_code,
        gr._source_system,
        gr._batch_id
    from {{ ref('stg_wms__goods_receipt') }} as gr
    left join {{ ref('stg_erp__purchase_order_line') }} as pol
        on gr.po_line_id = pol.po_line_id
    left join {{ ref('stg_erp__purchase_order') }} as po
        on pol.po_id = po.po_id
    {% if is_incremental() %}
    where cast(strftime(gr.receipt_date, '%Y%m%d') as integer)
        >= (select coalesce(max(date_key), 0) - 7 from {{ this }})
    {% endif %}
)

select
    {{ surrogate_key(['receipt_id']) }} as goods_receipt_key,
    cast(strftime(receipt_date, '%Y%m%d') as integer) as date_key,
    coalesce(dp.product_key, -1) as product_key,
    coalesce(dsup.supplier_key, -1) as supplier_key,
    coalesce(dwh.warehouse_key, -1) as warehouse_key,
    coalesce(dg.geography_key, -1) as geography_key,
    coalesce(dcur.currency_key, -1) as currency_key,
    po_line_id,
    received_quantity,
    round(received_quantity * unit_cost_eur, 2) as received_amount_eur,
    current_timestamp as loaded_at,
    _source_system as source_system,
    _batch_id as batch_id
from receipts
left join {{ ref('dim_product') }} as dp
    on receipts.product_id = dp.product_id
    and receipts.receipt_date between dp.valid_from and dp.valid_to
left join {{ ref('dim_supplier') }} as dsup
    on receipts.supplier_id = dsup.supplier_id
    and receipts.receipt_date between dsup.valid_from and dsup.valid_to
left join {{ ref('dim_warehouse') }} as dwh
    on receipts.warehouse_id = dwh.warehouse_id
    and receipts.receipt_date between dwh.valid_from and dwh.valid_to
left join {{ ref('dim_geography') }} as dg
    on dwh.country_code = dg.country_code
left join {{ ref('dim_currency') }} as dcur
    on receipts.currency_code = dcur.currency_code
