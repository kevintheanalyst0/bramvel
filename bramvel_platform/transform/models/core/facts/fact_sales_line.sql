{{
    config(
        materialized='incremental',
        unique_key='sales_line_key',
        incremental_strategy='delete+insert'
    )
}}

-- Grain: one row per line, per transaction, per store or fulfilment location, per day.
--
-- Known gaps, carried as documented defaults rather than invented data:
--   employee_key   always -2: source captures no cashier/agent on a sale.
--   warehouse_key  always -2: source captures no fulfilment warehouse on a sale.
--   promotion_key  -1 (Unknown) when is_promotional, else -2: source has no
--                  promotion_id, only the flag (see dim_promotion).
--   cost_amount_*  derived from dim product's average opening standard cost
--                  (stg_wms__inventory_position) — the source has no per-sale
--                  cost, only a one-time opening cost snapshot.
--   *_eur amounts  converted using the monthly exchange rate closest to the
--                  transaction month (source publishes monthly, not daily,
--                  rates).
--   net_sales_amount_local is derived as gross - discount, not passed
--                  through from the source's own net_amount: the two can
--                  differ by a few cents in the raw data (floating point
--                  noise), which would break the identity this warehouse
--                  guarantees to the cent.
--
-- customer_key resolves through mdm_customer_crosswalk (EATP-005) before
-- joining dim_customer: a sale made under a customer_id that turned out to
-- be a duplicate registration must attribute to the golden customer, not
-- fall back to -1 Unknown just because its own customer_id no longer has a
-- row in dim_customer.

with product_cost as (
    select
        product_id,
        avg(standard_cost_eur) as avg_standard_cost_eur
    from {{ ref('stg_wms__inventory_position') }}
    group by product_id
),

lines as (
    select
        sl.line_id,
        sl.transaction_id,
        sl.line_number,
        sl.product_id,
        sl.sold_quantity,
        round(sl.gross_sales_amount_local, 2) as gross_sales_amount_local,
        round(sl.discount_amount_local, 2) as discount_amount_local,
        round(sl.gross_sales_amount_local, 2) - round(sl.discount_amount_local, 2)
            as net_sales_amount_local,
        round(sl.tax_amount_local, 2) as tax_amount_local,
        sl.is_promotional,
        st.transaction_date,
        st.channel,
        st.store_id,
        st.customer_id,
        st.country_code,
        st.currency_code,
        sl._source_system,
        sl._batch_id
    from {{ ref('stg_pos__sales_line') }} as sl
    inner join {{ ref('stg_pos__sales_transaction') }} as st
        on sl.transaction_id = st.transaction_id
    {% if is_incremental() %}
    where cast(strftime(st.transaction_date, '%Y%m%d') as integer)
        >= (select coalesce(max(date_key), 0) - 7 from {{ this }})
    {% endif %}
),

resolved as (
    select
        l.line_id,
        l.transaction_id,
        l.line_number,
        cast(strftime(l.transaction_date, '%Y%m%d') as integer) as date_key,
        coalesce(dp.product_key, -1) as product_key,
        coalesce(dc.customer_key, -1) as customer_key,
        case when l.store_id is null then -2 else coalesce(ds.store_key, -1) end as store_key,
        -2 as warehouse_key,
        -2 as employee_key,
        coalesce(dg.geography_key, -1) as geography_key,
        coalesce(dsc.sales_channel_key, -1) as sales_channel_key,
        case when l.is_promotional then -1 else -2 end as promotion_key,
        coalesce(dcur.currency_key, -1) as currency_key,
        l.transaction_id as transaction_number,
        l.line_number,
        l.sold_quantity,
        l.gross_sales_amount_local,
        l.discount_amount_local,
        l.net_sales_amount_local,
        l.tax_amount_local,
        l.sold_quantity * coalesce(pc.avg_standard_cost_eur, 0) as cost_amount_eur,
        coalesce(er.rate_to_eur, 1.0) as rate_to_eur,
        l._source_system,
        l._batch_id
    from lines as l
    left join product_cost as pc on l.product_id = pc.product_id
    left join {{ ref('dim_product') }} as dp
        on l.product_id = dp.product_id
        and l.transaction_date between dp.valid_from and dp.valid_to
    left join {{ ref('mdm_customer_crosswalk') }} as cw
        on l.customer_id = cw.source_customer_id
    left join {{ ref('dim_customer') }} as dc
        on coalesce(cw.golden_customer_id, l.customer_id) = dc.customer_id
        and l.transaction_date between dc.valid_from and dc.valid_to
    left join {{ ref('dim_store') }} as ds
        on l.store_id = ds.store_id
        and l.transaction_date between ds.valid_from and ds.valid_to
    left join {{ ref('dim_geography') }} as dg
        on l.country_code = dg.country_code
    left join {{ ref('dim_sales_channel') }} as dsc
        on l.channel = dsc.raw_channel_code
    left join {{ ref('dim_currency') }} as dcur
        on l.currency_code = dcur.currency_code
    left join {{ ref('stg_reference__exchange_rate') }} as er
        on l.currency_code = er.currency_code
        and date_trunc('month', l.transaction_date) = er.snapshot_date
),

with_eur as (
    select
        *,
        round(gross_sales_amount_local * rate_to_eur, 2) as gross_sales_amount_eur_calc,
        round(discount_amount_local * rate_to_eur, 2) as discount_amount_eur_calc,
        round(cost_amount_eur, 2) as cost_amount_eur_calc
    from resolved
)

select
    {{ surrogate_key(['transaction_id', 'line_number']) }} as sales_line_key,
    {{ surrogate_key(['transaction_id']) }} as sales_transaction_key,
    date_key,
    product_key,
    customer_key,
    store_key,
    warehouse_key,
    employee_key,
    geography_key,
    sales_channel_key,
    promotion_key,
    currency_key,
    transaction_number,
    line_number,
    sold_quantity,
    gross_sales_amount_local,
    discount_amount_local,
    net_sales_amount_local,
    tax_amount_local,
    round(cost_amount_eur_calc / nullif(rate_to_eur, 0), 2) as cost_amount_local,
    gross_sales_amount_eur_calc as gross_sales_amount_eur,
    discount_amount_eur_calc as discount_amount_eur,
    gross_sales_amount_eur_calc - discount_amount_eur_calc as net_sales_amount_eur,
    round(tax_amount_local * rate_to_eur, 2) as tax_amount_eur,
    cost_amount_eur_calc as cost_amount_eur,
    current_timestamp as loaded_at,
    _source_system as source_system,
    _batch_id as batch_id
from with_eur
