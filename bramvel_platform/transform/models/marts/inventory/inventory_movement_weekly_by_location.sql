{{ config(materialized='table') }}

-- Grain: one row per week (week-ending Sunday, the same weekly cadence as
-- fact_inventory_snapshot), location, movement type. Rolled up from
-- fact_inventory_movement -- quantity and movement_value_eur are additive,
-- safe to sum within the week; nothing here is ever summed across weeks.
-- product_key is deliberately not part of the grain: this table exists for
-- network/location-level movement trends (receipts vs. sales vs. shrink
-- volume over time), the level docs/governance/visualization-guide.md's
-- inventory heatmap and shrinkage views need. Any product-level cut of a
-- movement metric (e.g. shrinkage by category) goes through the semantic
-- layer's shrinkage_pct metric directly, per ADR-008.

with week_ending as (
    select
        iso_year,
        iso_week,
        max(date_key) as week_ending_date_key
    from {{ ref('dim_date') }}
    where iso_year is not null
    group by iso_year, iso_week
)

select
    we.week_ending_date_key,
    m.store_key,
    m.warehouse_key,
    m.currency_key,
    m.movement_type,
    sum(m.quantity) as quantity,
    sum(m.movement_value_eur) as movement_value_eur,
    count(*) as movement_count,
    current_timestamp as loaded_at
from {{ ref('fact_inventory_movement') }} as m
inner join {{ ref('dim_date') }} as d on m.date_key = d.date_key
inner join week_ending as we on d.iso_year = we.iso_year and d.iso_week = we.iso_week
group by
    we.week_ending_date_key,
    m.store_key,
    m.warehouse_key,
    m.currency_key,
    m.movement_type
