{{
    config(
        materialized='incremental',
        unique_key='inventory_movement_key',
        incremental_strategy='delete+insert'
    )
}}

-- Grain: one row per stock movement. Same location resolution as
-- fact_inventory_snapshot. supplier_key and employee_key are always -2:
-- the source records neither on a movement. movement_value_eur is derived
-- the same way as on_hand_value_eur.

with product_cost as (
    select
        product_id,
        avg(standard_cost_eur) as avg_standard_cost_eur
    from {{ ref('stg_wms__inventory_position') }}
    group by product_id
),

mvt as (
    select
        movement_id,
        movement_date,
        movement_type,
        product_id,
        location_id,
        quantity,
        _source_system,
        _batch_id
    from {{ ref('stg_wms__inventory_movement') }}
    {% if is_incremental() %}
    where cast(strftime(movement_date, '%Y%m%d') as integer)
        >= (select coalesce(max(date_key), 0) - 7 from {{ this }})
    {% endif %}
)

select
    {{ surrogate_key(['m.movement_id']) }} as inventory_movement_key,
    cast(strftime(m.movement_date, '%Y%m%d') as integer) as date_key,
    coalesce(dp.product_key, -1) as product_key,
    -2 as supplier_key,
    -2 as employee_key,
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
    m.movement_type,
    m.quantity,
    round(m.quantity * pc.avg_standard_cost_eur, 2) as movement_value_eur,
    current_timestamp as loaded_at,
    m._source_system as source_system,
    m._batch_id as batch_id
from mvt as m
left join product_cost as pc on m.product_id = pc.product_id
left join {{ ref('dim_product') }} as dp
    on m.product_id = dp.product_id
    and m.movement_date between dp.valid_from and dp.valid_to
left join {{ ref('dim_store') }} as dst
    on m.location_id = dst.store_id
    and m.movement_date between dst.valid_from and dst.valid_to
left join {{ ref('dim_warehouse') }} as dwh
    on m.location_id = dwh.warehouse_id
    and m.movement_date between dwh.valid_from and dwh.valid_to
left join {{ ref('dim_currency') }} as dcur
    on dcur.currency_code = 'EUR'
