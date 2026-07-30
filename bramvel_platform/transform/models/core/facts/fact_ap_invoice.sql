{{
    config(
        materialized='incremental',
        unique_key='ap_invoice_key',
        incremental_strategy='delete+insert'
    )
}}

-- Grain: one row per supplier invoice, updated in place (OPEN -> PAID).
-- Accumulating snapshot: recomputed in full each run, same reasoning as
-- fact_purchase_order_line. amount_eur is the only amount the source gives
-- — currency_key is always EUR.

with invoices as (
    select
        invoice_id,
        supplier_id,
        invoice_date,
        due_date,
        amount_eur,
        payment_status,
        payment_date,
        _source_system,
        _batch_id
    from {{ ref('stg_erp__ap_invoice') }}
)

select
    {{ surrogate_key(['invoice_id']) }} as ap_invoice_key,
    cast(strftime(i.invoice_date, '%Y%m%d') as integer) as invoice_date_key,
    cast(strftime(i.due_date, '%Y%m%d') as integer) as due_date_key,
    case
        when i.payment_date is not null
            then cast(strftime(i.payment_date, '%Y%m%d') as integer)
    end as payment_date_key,
    coalesce(dsup.supplier_key, -1) as supplier_key,
    coalesce(dcur.currency_key, -1) as currency_key,
    i.invoice_id as invoice_number,
    i.payment_status,
    round(i.amount_eur, 2) as invoice_amount_eur,
    current_timestamp as loaded_at,
    i._source_system as source_system,
    i._batch_id as batch_id
from invoices as i
left join {{ ref('dim_supplier') }} as dsup
    on i.supplier_id = dsup.supplier_id
    and i.invoice_date between dsup.valid_from and dsup.valid_to
left join {{ ref('dim_currency') }} as dcur
    on dcur.currency_code = 'EUR'
