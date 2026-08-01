{{ config(materialized='table') }}

-- Grain: one row per SKU, one location (store or warehouse), one week --
-- identical grain to core.fact_inventory_snapshot. Adds days_of_supply and
-- an excess flag for the Excess & Slow Movers report.
--
-- days_of_supply reuses, to the calendar day, the same definition as
-- bramvel_platform.semantic.engine.computed.excess_inventory_value: latest
-- on_hand_quantity / average daily units sold over the trailing 90 calendar
-- days ending the day before the snapshot, joined on product + store.
-- Warehouses never sell (docs/domains/inventory.md), so warehouse-located
-- rows (store_key = -2 on this fact, per fact_inventory_snapshot's location
-- resolution) must resolve to a NULL avg_daily_units_sold_90d and never be
-- flagged excess -- the same treatment the semantic layer metric gives
-- them. That requires excluding store_key = -2 from the sales side of the
-- join too: on fact_sales_line, -2 means something unrelated ("pure
-- e-commerce", per docs/catalogs/conformed-dimensions.md's reference
-- fact_sales_line definition), not "no store" -- the two facts reuse the
-- same special-member key for different meanings. Left unfiltered, every
-- warehouse row would incorrectly match against network-wide e-commerce
-- demand for that product and produce a nonsense (usually enormous)
-- days_of_supply figure instead of NULL.
--
-- is_stockout follows the same "active assortment" approximation documented
-- on the stockout_rate_pct metric in bramvel_platform/semantic/registry/
-- inventory.yaml: the physical model has no separate active-assortment
-- flag, so every SKU-location row present in fact_inventory_snapshot (a SKU
-- never ranged at a location gets no snapshot row at all) is, by
-- construction, active assortment.

with snapshot_dates as (
    select distinct
        f.date_key,
        d.calendar_date
    from {{ ref('fact_inventory_snapshot') }} as f
    inner join {{ ref('dim_date') }} as d on f.date_key = d.date_key
),

sales_daily as (
    select
        s.product_key,
        s.store_key,
        d.calendar_date,
        s.sold_quantity
    from {{ ref('fact_sales_line') }} as s
    inner join {{ ref('dim_date') }} as d on s.date_key = d.date_key
    where s.store_key > 0
),

usage_by_snapshot_date as (
    select
        sd.date_key as snapshot_date_key,
        sa.product_key,
        sa.store_key,
        sum(sa.sold_quantity) / 90.0 as avg_daily_units_sold_90d
    from snapshot_dates as sd
    inner join sales_daily as sa
        on sa.calendar_date between sd.calendar_date - interval 90 day
        and sd.calendar_date - interval 1 day
    group by sd.date_key, sa.product_key, sa.store_key
)

select
    p.date_key,
    p.product_key,
    p.supplier_key,
    p.store_key,
    p.warehouse_key,
    p.currency_key,
    p.on_hand_quantity,
    p.on_hand_value_eur,
    u.avg_daily_units_sold_90d,
    p.on_hand_quantity / nullif(u.avg_daily_units_sold_90d, 0) as days_of_supply,
    coalesce(
        (p.on_hand_quantity / nullif(u.avg_daily_units_sold_90d, 0)) > 90, false
    ) as is_excess,
    p.on_hand_quantity = 0 as is_stockout,
    current_timestamp as loaded_at
from {{ ref('fact_inventory_snapshot') }} as p
left join usage_by_snapshot_date as u
    on p.date_key = u.snapshot_date_key
    and p.product_key = u.product_key
    and p.store_key = u.store_key
