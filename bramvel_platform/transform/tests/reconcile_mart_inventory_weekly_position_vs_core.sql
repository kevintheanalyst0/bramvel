-- EATP-009 acceptance criterion: inventory value reconciles to core within
-- EUR 0.01. inventory_weekly_position_by_sku_location carries
-- on_hand_quantity and on_hand_value_eur through unchanged from
-- fact_inventory_snapshot; if the days_of_supply enrichment join fanned out
-- any row, these totals would drift. An empty result set is a pass.

with mart as (
    select
        sum(on_hand_quantity) as on_hand_quantity,
        sum(on_hand_value_eur) as on_hand_value_eur,
        count(*) as row_count
    from {{ ref('inventory_weekly_position_by_sku_location') }}
),

core as (
    select
        sum(on_hand_quantity) as on_hand_quantity,
        sum(on_hand_value_eur) as on_hand_value_eur,
        count(*) as row_count
    from {{ ref('fact_inventory_snapshot') }}
)

select
    mart.on_hand_value_eur as mart_on_hand_value_eur,
    core.on_hand_value_eur as core_on_hand_value_eur,
    abs(mart.on_hand_value_eur - core.on_hand_value_eur) as variance_eur,
    mart.row_count as mart_row_count,
    core.row_count as core_row_count
from mart
cross join core
where
    abs(mart.on_hand_value_eur - core.on_hand_value_eur) > 0.01
    or mart.row_count <> core.row_count
