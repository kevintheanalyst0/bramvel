{{ config(materialized='table') }}

-- Grain: one row per origin warehouse, destination type, calendar month.
-- Feeds the Network Performance and Service Levels tabs (docs/governance/
-- visualization-guide.md's EATP-015 mapping, translated to retail terms:
-- "performance by plant" -> performance by warehouse, "production" ->
-- warehouse throughput). destination_type distinguishes the DC-to-RW
-- internal hop from receiver-facing legs (store, customer) -- filtering to
-- destination_type <> 'warehouse' reproduces on_time_delivery_pct_logistics
-- and perfect_order_rate_pct's own scoping (bramvel_platform/semantic/
-- registry/logistics.yaml), pre-aggregated so the dashboard does not
-- re-scan the full fact_shipment history on every request.
--
-- is_complete/is_undamaged are EATP-015 synthetic implementation-choice
-- columns on fact_shipment -- see that model's header.

select
    f.warehouse_key,
    f.destination_type,
    d.year,
    d.month,
    count(*) as shipment_count,
    count(*) filter (where f.status = 'FAILED') as failed_count,
    count(*) filter (
        where f.delivery_date_key is not null
        and f.delivery_date_key <= f.promised_delivery_date_key
    ) as on_time_count,
    count(*) filter (where f.is_complete) as complete_count,
    count(*) filter (where f.is_undamaged) as undamaged_count,
    count(*) filter (
        where f.delivery_date_key is not null
        and f.delivery_date_key <= f.promised_delivery_date_key
        and f.is_complete
        and f.is_undamaged
    ) as perfect_order_count,
    sum(f.weight_kg) as weight_kg,
    sum(f.freight_cost_eur) as freight_cost_eur,
    current_timestamp as loaded_at
from {{ ref('fact_shipment') }} as f
inner join {{ ref('dim_date') }} as d on f.dispatch_date_key = d.date_key
group by f.warehouse_key, f.destination_type, d.year, d.month
