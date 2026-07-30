{{
    config(
        materialized='incremental',
        unique_key='inventory_snapshot_key',
        incremental_strategy='delete+insert'
    )
}}

-- Grain: one row per SKU, one location, one week. location_id resolves to
-- either a store or a warehouse — the two id spaces never overlap in the
-- source, so at most one of store_key/warehouse_key is ever real.
-- supplier_key is always -2: the source carries no primary-supplier
-- attribute for a SKU, only per-purchase-order supplier links.
-- on_hand_value_eur is derived (quantity x average standard cost) to make
-- the currency dimension meaningful on a fact that is otherwise
-- quantity-only.

with product_cost as (
    select
        product_id,
        avg(standard_cost_eur) as avg_standard_cost_eur
    from {{ ref('stg_wms__inventory_position') }}
    group by product_id
),

snap as (
    select
        snapshot_id,
        snapshot_date,
        product_id,
        location_id,
        on_hand_quantity,
        _source_system,
        _batch_id
    from {{ ref('stg_wms__inventory_snapshot') }}
    {% if is_incremental() %}
    where cast(strftime(snapshot_date, '%Y%m%d') as integer)
        >= (select coalesce(max(date_key), 0) - 7 from {{ this }})
    {% endif %}
)

select
    {{ surrogate_key(['s.snapshot_id']) }} as inventory_snapshot_key,
    cast(strftime(s.snapshot_date, '%Y%m%d') as integer) as date_key,
    coalesce(dp.product_key, -1) as product_key,
    -2 as supplier_key,
    case
        when dst.store_key is not null then dst.store_key
        when dwh.warehouse_key is not null then -2
        else -1
    end as store_key,
    case
        when dwh.warehouse_key is not null then dwh.warehouse_key
        when dst.store_key is not null then -2
        else -1
    end as warehouse_key,
    coalesce(dcur.currency_key, -2) as currency_key,
    s.on_hand_quantity,
    round(s.on_hand_quantity * pc.avg_standard_cost_eur, 2) as on_hand_value_eur,
    current_timestamp as loaded_at,
    s._source_system as source_system,
    s._batch_id as batch_id
from snap as s
left join product_cost as pc on s.product_id = pc.product_id
left join {{ ref('dim_product') }} as dp
    on s.product_id = dp.product_id
    and s.snapshot_date between dp.valid_from and dp.valid_to
left join {{ ref('dim_store') }} as dst
    on s.location_id = dst.store_id
    and s.snapshot_date between dst.valid_from and dst.valid_to
left join {{ ref('dim_warehouse') }} as dwh
    on s.location_id = dwh.warehouse_id
    and s.snapshot_date between dwh.valid_from and dwh.valid_to
left join {{ ref('dim_currency') }} as dcur
    on dcur.currency_code = 'EUR'
