{{ config(materialized='table') }}

-- Grain: one row per supplier, product category, warehouse -- full history
-- (2021-01-01 to 2025-12-31). Feeds the Spend Analysis tab and the Sankey
-- (Supplier -> Category -> Warehouse, docs/governance/visualization-guide.md)
-- without re-scanning 1.2M fact_purchase_order_line rows on every request.
--
-- Every status is included, not just RECEIVED: docs/domains/procurement.md
-- "Cancelled lines are excluded from all performance metrics but retained in
-- the fact" -- this is the spend view, so a cancelled line's committed-but-
-- never-paid ordered_amount_eur must stay visible (cancelled_line_count,
-- cancelled_ordered_amount_eur) even though received_amount_eur (actual
-- spend) is correctly 0 for it, exactly like the semantic layer's
-- purchase_spend metric.

select
    f.supplier_key,
    p.category,
    f.warehouse_key,
    count(*) as line_count,
    count(*) filter (where f.status = 'CANCELLED') as cancelled_line_count,
    sum(f.ordered_amount_eur) as ordered_amount_eur,
    sum(f.ordered_amount_eur) filter (where f.status = 'CANCELLED') as cancelled_ordered_amount_eur,
    sum(f.received_amount_eur) as received_amount_eur,
    current_timestamp as loaded_at
from {{ ref('fact_purchase_order_line') }} as f
inner join {{ ref('dim_product') }} as p on f.product_key = p.product_key
group by f.supplier_key, p.category, f.warehouse_key
