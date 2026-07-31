{{
    config(
        materialized='incremental',
        unique_key='service_case_key',
        incremental_strategy='delete+insert'
    )
}}

-- Grain: one row per customer service case. Accumulating snapshot
-- (OPEN -> CLOSED), recomputed in full each run.
-- product_key is always -2: a case relates to a whole transaction, not a
-- single SKU (a transaction can have several lines) — same reasoning as
-- fact_shipment. sales_channel_key resolves via the shared channel seed;
-- 'email' has no match in the catalog's 6 canonical channels, so it
-- resolves to -1 (Unknown) rather than inventing a 7th value.
--
-- customer_key resolves through mdm_customer_crosswalk (EATP-005) before
-- joining dim_customer — see fact_sales_line.sql's header for why.

with cases as (
    select
        case_id,
        customer_id,
        related_transaction_id,
        case_type,
        channel,
        opened_at,
        closed_at,
        status,
        reopen_count,
        handling_employee_id,
        satisfaction_score,
        _source_system,
        _batch_id
    from {{ ref('stg_crm__service_case') }}
)

select
    {{ surrogate_key(['case_id']) }} as service_case_key,
    cast(strftime(c.opened_at, '%Y%m%d') as integer) as opened_date_key,
    case
        when c.closed_at is not null
            then cast(strftime(c.closed_at, '%Y%m%d') as integer)
    end as closed_date_key,
    -2 as product_key,
    coalesce(dc.customer_key, -1) as customer_key,
    coalesce(demp.employee_key, -1) as handling_employee_key,
    coalesce(dg.geography_key, -1) as geography_key,
    coalesce(dsc.sales_channel_key, -1) as sales_channel_key,
    c.case_id as case_number,
    c.related_transaction_id,
    c.case_type,
    c.status,
    c.reopen_count,
    c.satisfaction_score,
    current_timestamp as loaded_at,
    c._source_system as source_system,
    c._batch_id as batch_id
from cases as c
left join {{ ref('mdm_customer_crosswalk') }} as cw
    on c.customer_id = cw.source_customer_id
left join {{ ref('dim_customer') }} as dc
    on coalesce(cw.golden_customer_id, c.customer_id) = dc.customer_id
    and cast(c.opened_at as date) between dc.valid_from and dc.valid_to
left join {{ ref('dim_employee') }} as demp
    on c.handling_employee_id = demp.employee_id
    and cast(c.opened_at as date) between demp.valid_from and demp.valid_to
left join {{ ref('dim_geography') }} as dg
    on dc.country_code = dg.country_code
left join {{ ref('dim_sales_channel') }} as dsc
    on c.channel = dsc.raw_channel_code
