{{
    config(
        materialized='incremental',
        unique_key='purchase_order_line_key',
        incremental_strategy='delete+insert'
    )
}}

-- Grain: one row per PO line, updated in place through its lifecycle
-- (OPEN -> RECEIVED / CANCELLED). Accumulating snapshot: recomputed in full
-- on every run rather than date-windowed, since a line's milestones can
-- change independent of order_date.

with receipts as (
    select
        po_line_id,
        sum(received_quantity) as received_quantity,
        min(receipt_date) as first_receipt_date,
        max(receipt_date) as last_receipt_date
    from {{ ref('stg_wms__goods_receipt') }}
    group by po_line_id
),

lines as (
    select
        pol.po_line_id,
        pol.po_id,
        pol.line_number,
        pol.product_id,
        pol.ordered_quantity,
        pol.unit_cost_eur,
        pol.promised_date,
        pol.status,
        po.order_date,
        po.supplier_id,
        po.warehouse_id,
        po.buyer_employee_id,
        po.currency_code,
        r.received_quantity,
        r.first_receipt_date,
        r.last_receipt_date,
        pol._source_system,
        pol._batch_id
    from {{ ref('stg_erp__purchase_order_line') }} as pol
    left join {{ ref('stg_erp__purchase_order') }} as po
        on pol.po_id = po.po_id
    left join receipts as r
        on pol.po_line_id = r.po_line_id
)

select
    {{ surrogate_key(['po_line_id']) }} as purchase_order_line_key,
    po_id as po_number,
    line_number,
    cast(strftime(order_date, '%Y%m%d') as integer) as order_date_key,
    cast(strftime(promised_date, '%Y%m%d') as integer) as promised_date_key,
    case
        when last_receipt_date is not null
            then cast(strftime(last_receipt_date, '%Y%m%d') as integer)
    end as receipt_date_key,
    -- EATP-010: docs/domains/procurement.md distinguishes "first receipt
    -- date" (Lead Time) from "last receipt date" (OTIF's evaluation of a
    -- multi-shipment line at final receipt, receipt_date_key above) --
    -- two different questions (how fast did delivery start vs. did the
    -- order finish complete and on time), both needing their own column.
    case
        when first_receipt_date is not null
            then cast(strftime(first_receipt_date, '%Y%m%d') as integer)
    end as first_receipt_date_key,
    coalesce(dp.product_key, -1) as product_key,
    coalesce(dsup.supplier_key, -1) as supplier_key,
    coalesce(dwh.warehouse_key, -1) as warehouse_key,
    coalesce(demp.employee_key, -1) as buyer_employee_key,
    coalesce(dcur.currency_key, -1) as currency_key,
    status,
    ordered_quantity,
    coalesce(received_quantity, 0) as received_quantity,
    round(unit_cost_eur, 2) as unit_cost_eur,
    round(ordered_quantity * unit_cost_eur, 2) as ordered_amount_eur,
    round(coalesce(received_quantity, 0) * unit_cost_eur, 2) as received_amount_eur,
    current_timestamp as loaded_at,
    _source_system as source_system,
    _batch_id as batch_id
from lines
left join {{ ref('dim_product') }} as dp
    on lines.product_id = dp.product_id
    and lines.order_date between dp.valid_from and dp.valid_to
left join {{ ref('dim_supplier') }} as dsup
    on lines.supplier_id = dsup.supplier_id
    and lines.order_date between dsup.valid_from and dsup.valid_to
left join {{ ref('dim_warehouse') }} as dwh
    on lines.warehouse_id = dwh.warehouse_id
    and lines.order_date between dwh.valid_from and dwh.valid_to
left join {{ ref('dim_currency') }} as dcur
    on lines.currency_code = dcur.currency_code
left join {{ ref('dim_employee') }} as demp
    on lines.buyer_employee_id = demp.employee_id
    and lines.order_date between demp.valid_from and demp.valid_to
