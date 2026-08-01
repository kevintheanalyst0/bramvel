-- EATP-009: mart_inventory movement totals reconcile to core within EUR
-- 0.01. inventory_movement_weekly_by_location sums quantity and
-- movement_value_eur (both additive) within week + location + movement
-- type; summed back up across every row, the mart's total must equal
-- core's. An empty result set is a pass.

with mart as (
    select
        sum(quantity) as quantity,
        sum(movement_value_eur) as movement_value_eur
    from {{ ref('inventory_movement_weekly_by_location') }}
),

core as (
    select
        sum(quantity) as quantity,
        sum(movement_value_eur) as movement_value_eur
    from {{ ref('fact_inventory_movement') }}
)

select
    mart.movement_value_eur as mart_movement_value_eur,
    core.movement_value_eur as core_movement_value_eur,
    abs(mart.movement_value_eur - core.movement_value_eur) as variance_eur
from mart
cross join core
where abs(mart.movement_value_eur - core.movement_value_eur) > 0.01
