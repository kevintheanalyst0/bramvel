{{
    config(
        materialized='incremental',
        unique_key='shipment_key',
        incremental_strategy='delete+insert'
    )
}}

-- Grain: one row per shipment leg. origin is always a warehouse in this
-- source, so warehouse_key represents the origin; destination resolves to
-- exactly one of customer_key / store_key depending on destination_type.
-- product_key is always -2: a leg can carry a mixed multi-SKU load, so no
-- single product applies at this grain (a deliberate deviation from a
-- literal reading of the bus matrix). carrier_id stays a degenerate
-- attribute — no dim_carrier in the catalog's 12.
--
-- customer_key resolves through mdm_customer_crosswalk (EATP-005) before
-- joining dim_customer — see fact_sales_line.sql's header for why.
--
-- EATP-015: promised_delivery_date_key was missing here even though
-- stg_tms__shipment already carries promised_delivery_date — a bug that
-- left on_time_delivery_pct_logistics and perfect_order_rate_pct blocked
-- in the semantic registry since EATP-002/003 for no real reason. Fixed by
-- adding the column below (same precedent as EATP-010's first_receipt_date_key
-- fix). is_complete/is_undamaged are new EATP-015 columns, sourced from
-- shipment.py's synthetic implementation-choice rates (see that file's
-- header) since no source system ever captured either signal.

with ship as (
    select
        shipment_id,
        parent_shipment_id,
        leg_number,
        transaction_id,
        origin_type,
        origin_id,
        destination_type,
        destination_id,
        carrier_id,
        dispatch_date,
        promised_delivery_date,
        actual_delivery_date,
        status,
        weight_kg,
        freight_cost_eur,
        is_complete,
        is_undamaged,
        _source_system,
        _batch_id
    from {{ ref('stg_tms__shipment') }}
    {% if is_incremental() %}
    where cast(strftime(dispatch_date, '%Y%m%d') as integer)
        >= (select coalesce(max(dispatch_date_key), 0) - 7 from {{ this }})
    {% endif %}
)

select
    {{ surrogate_key(['shipment_id', 'leg_number']) }} as shipment_key,
    cast(strftime(s.dispatch_date, '%Y%m%d') as integer) as dispatch_date_key,
    case
        when s.actual_delivery_date is not null
            then cast(strftime(s.actual_delivery_date, '%Y%m%d') as integer)
    end as delivery_date_key,
    cast(strftime(s.promised_delivery_date, '%Y%m%d') as integer) as promised_delivery_date_key,
    -2 as product_key,
    case
        when s.destination_type = 'customer'
            then coalesce(dc.customer_key, -1)
        else -2
    end as customer_key,
    case
        when s.destination_type = 'store'
            then coalesce(dst.store_key, -1)
        else -2
    end as store_key,
    coalesce(dwh.warehouse_key, -1) as warehouse_key,
    coalesce(dg.geography_key, -1) as geography_key,
    s.shipment_id as shipment_number,
    s.parent_shipment_id,
    s.leg_number,
    s.transaction_id,
    s.carrier_id,
    s.origin_type,
    s.destination_type,
    s.status,
    s.weight_kg,
    round(s.freight_cost_eur, 2) as freight_cost_eur,
    s.is_complete,
    s.is_undamaged,
    current_timestamp as loaded_at,
    s._source_system as source_system,
    s._batch_id as batch_id
from ship as s
left join {{ ref('dim_warehouse') }} as dwh
    on s.origin_id = dwh.warehouse_id
    and s.dispatch_date between dwh.valid_from and dwh.valid_to
left join {{ ref('mdm_customer_crosswalk') }} as cw
    on s.destination_type = 'customer'
    and s.destination_id = cw.source_customer_id
left join {{ ref('dim_customer') }} as dc
    on s.destination_type = 'customer'
    and coalesce(cw.golden_customer_id, s.destination_id) = dc.customer_id
    and s.dispatch_date between dc.valid_from and dc.valid_to
left join {{ ref('dim_store') }} as dst
    on s.destination_type = 'store'
    and s.destination_id = dst.store_id
    and s.dispatch_date between dst.valid_from and dst.valid_to
left join {{ ref('dim_geography') }} as dg
    on coalesce(dst.country_code, dwh.country_code) = dg.country_code
