{{
    config(
        materialized='incremental',
        unique_key='return_line_key',
        incremental_strategy='delete+insert'
    )
}}

-- Grain: one row per returned line. Currency and country come from the
-- original transaction (returns carry no currency of their own).
-- return_reason and disposition stay degenerate — no dimension for them
-- in the catalog.
--
-- customer_key resolves through mdm_customer_crosswalk (EATP-005) before
-- joining dim_customer — see fact_sales_line.sql's header for why.

with returns as (
    select
        r.return_id,
        r.original_sales_line_id,
        r.original_transaction_id,
        r.product_id,
        r.customer_id,
        r.channel,
        r.return_date,
        r.quantity_returned,
        r.refund_amount,
        r.return_reason,
        r.disposition,
        st.country_code,
        st.currency_code,
        r._source_system,
        r._batch_id
    from {{ ref('stg_pos__return') }} as r
    left join {{ ref('stg_pos__sales_transaction') }} as st
        on r.original_transaction_id = st.transaction_id
    {% if is_incremental() %}
    where cast(strftime(r.return_date, '%Y%m%d') as integer)
        >= (select coalesce(max(date_key), 0) - 7 from {{ this }})
    {% endif %}
),

resolved as (
    select
        rt.return_id,
        rt.original_sales_line_id,
        rt.original_transaction_id,
        cast(strftime(rt.return_date, '%Y%m%d') as integer) as date_key,
        coalesce(dp.product_key, -1) as product_key,
        coalesce(dc.customer_key, -1) as customer_key,
        coalesce(dg.geography_key, -1) as geography_key,
        coalesce(dsc.sales_channel_key, -1) as sales_channel_key,
        coalesce(dcur.currency_key, -1) as currency_key,
        rt.quantity_returned,
        round(rt.refund_amount, 2) as refund_amount_local,
        round(rt.refund_amount * coalesce(er.rate_to_eur, 1.0), 2) as refund_amount_eur,
        rt.return_reason,
        rt.disposition,
        rt._source_system,
        rt._batch_id
    from returns as rt
    left join {{ ref('dim_product') }} as dp
        on rt.product_id = dp.product_id
        and rt.return_date between dp.valid_from and dp.valid_to
    left join {{ ref('mdm_customer_crosswalk') }} as cw
        on rt.customer_id = cw.source_customer_id
    left join {{ ref('dim_customer') }} as dc
        on coalesce(cw.golden_customer_id, rt.customer_id) = dc.customer_id
        and rt.return_date between dc.valid_from and dc.valid_to
    left join {{ ref('dim_geography') }} as dg
        on rt.country_code = dg.country_code
    left join {{ ref('dim_sales_channel') }} as dsc
        on rt.channel = dsc.raw_channel_code
    left join {{ ref('dim_currency') }} as dcur
        on rt.currency_code = dcur.currency_code
    left join {{ ref('stg_reference__exchange_rate') }} as er
        on rt.currency_code = er.currency_code
        and date_trunc('month', rt.return_date) = er.snapshot_date
)

select
    {{ surrogate_key(['return_id']) }} as return_line_key,
    {{ surrogate_key(['original_transaction_id', 'original_sales_line_id']) }}
        as sales_line_key,
    date_key,
    product_key,
    customer_key,
    geography_key,
    sales_channel_key,
    currency_key,
    return_id as return_number,
    original_sales_line_id,
    quantity_returned,
    refund_amount_local,
    refund_amount_eur,
    return_reason,
    disposition,
    current_timestamp as loaded_at,
    _source_system as source_system,
    _batch_id as batch_id
from resolved
