{{ config(materialized='table') }}

-- Grain: one row per current supplier (dim_supplier.is_current, real members
-- only -- excludes the -1/-2 special members). Combines reliability, price
-- and quality per the charter, EATP-010's acceptance criterion "ranks all
-- 2,840 active suppliers": built with dim_supplier as the driving table and
-- LEFT JOINs to the fact, so a supplier with zero purchase orders still gets
-- a row (all performance columns NULL, ranked last) -- something the
-- semantic layer's resolver cannot produce, since it only ever aggregates
-- rows present in a fact and would silently omit them.
--
-- "Quality" and "price" have no formula in docs/catalogs/kpi-catalog.md and
-- no defect/standard-cost field exists anywhere in the generated source data
-- (purchase_price_variance is status: blocked in the registry for exactly
-- this reason). Two EATP-010 design decisions, documented here rather than
-- invented silently -- the same treatment EATP-009 gave its own ABC
-- classification convention:
--   * quality_proxy_pct: Fill Rate % (docs/catalogs/kpi-catalog.md) reused as
--     the best available proxy for delivery quality -- a chronic under- or
--     over-shipper is a real quality signal even without a defect flag.
--   * price_index_pct: this supplier's ordered_quantity-weighted average
--     unit cost, divided by what the *same product mix* would have cost at
--     the network's ordered_quantity-weighted average price per product --
--     not a raw average unit cost (meaningless across suppliers who carry
--     different products), and not the catalog's blocked Purchase Price
--     Variance. 100 = priced exactly at the peer average for the products it
--     supplies; under 100 is cheaper than peers, over 100 is more expensive.
-- Both are scoped to status = 'RECEIVED' for the reliability figures
-- (otif_pct, on_time_delivery_pct, fill_rate_pct, lead time), matching the
-- same fix applied to bramvel_platform/semantic/registry/procurement.yaml:
-- a cancelled or still-open line has no delivered outcome to score. Spend
-- and price_index use every status, since a price is agreed at order time
-- regardless of whether the line was later received, cancelled or is still
-- open.

with received_lines as (
    select
        f.supplier_key,
        f.receipt_date_key <= f.promised_date_key as is_on_time,
        f.received_quantity >= 0.98 * f.ordered_quantity as is_in_full,
        f.received_quantity,
        f.ordered_quantity,
        -- first_receipt_date_key, not receipt_date_key (last/final receipt,
        -- used for is_on_time above): docs/domains/procurement.md "Lead
        -- time is measured from order date to first receipt date" -- a
        -- different question from OTIF's completion check.
        date_diff('day', od.calendar_date, frd.calendar_date) as lead_time_days
    from {{ ref('fact_purchase_order_line') }} as f
    inner join {{ ref('dim_date') }} as od on f.order_date_key = od.date_key
    inner join {{ ref('dim_date') }} as frd on f.first_receipt_date_key = frd.date_key
    where f.status = 'RECEIVED'
),

performance_by_supplier as (
    select
        supplier_key,
        count(*) as received_line_count,
        count(*) filter (where is_on_time and is_in_full) as otif_line_count,
        count(*) filter (where is_on_time) as on_time_line_count,
        sum(received_quantity) as fill_received_quantity,
        sum(ordered_quantity) as fill_ordered_quantity,
        avg(lead_time_days) as avg_lead_time_days,
        stddev(lead_time_days) as lead_time_stddev_days
    from received_lines
    group by supplier_key
),

spend_by_supplier as (
    select
        supplier_key,
        count(*) as line_count,
        count(*) filter (where status = 'CANCELLED') as cancelled_line_count,
        sum(ordered_amount_eur) as ordered_amount_eur,
        sum(received_amount_eur) as received_amount_eur,
        sum(ordered_quantity * unit_cost_eur) as spend_weight,
        sum(ordered_quantity) as spend_quantity
    from {{ ref('fact_purchase_order_line') }}
    group by supplier_key
),

product_peer_price as (
    -- Network-wide, quantity-weighted average unit cost per product --
    -- across every supplier that carries it.
    select
        product_key,
        sum(ordered_quantity * unit_cost_eur) / nullif(sum(ordered_quantity), 0) as peer_avg_unit_cost
    from {{ ref('fact_purchase_order_line') }}
    group by product_key
),

price_by_supplier as (
    -- This supplier's exact product mix (by ordered_quantity), priced twice:
    -- once at its own unit_cost_eur, once at each product's peer average --
    -- so the comparison is same-basket, not distorted by product mix.
    select
        f.supplier_key,
        sum(f.ordered_quantity * f.unit_cost_eur) as own_priced_basket,
        sum(f.ordered_quantity * p.peer_avg_unit_cost) as peer_priced_basket
    from {{ ref('fact_purchase_order_line') }} as f
    inner join product_peer_price as p on f.product_key = p.product_key
    group by f.supplier_key
),

scored as (
    select
        s.supplier_key,
        s.supplier_id,
        s.supplier_name,
        s.country,
        coalesce(sp.line_count, 0) as purchase_order_line_count,
        coalesce(sp.cancelled_line_count, 0) as cancelled_line_count,
        coalesce(sp.ordered_amount_eur, 0) as ordered_amount_eur,
        coalesce(sp.received_amount_eur, 0) as purchase_spend_eur,
        perf.received_line_count,
        perf.otif_line_count::double / nullif(perf.received_line_count, 0) as otif_pct,
        perf.on_time_line_count::double / nullif(perf.received_line_count, 0) as on_time_delivery_pct,
        perf.fill_received_quantity / nullif(perf.fill_ordered_quantity, 0) as fill_rate_pct,
        perf.avg_lead_time_days,
        perf.lead_time_stddev_days,
        100.0 * pb.own_priced_basket / nullif(pb.peer_priced_basket, 0) as price_index_pct,
        -- Quality proxy: Fill Rate %, see header comment. Capped at 1.0 so
        -- over-delivery (data-quality exception per docs/domains/
        -- procurement.md, up to 105%) never scores *better* than a perfect
        -- 100% fill.
        least(perf.fill_received_quantity / nullif(perf.fill_ordered_quantity, 0), 1.0) as quality_proxy_pct
    from {{ ref('dim_supplier') }} as s
    left join spend_by_supplier as sp on s.supplier_key = sp.supplier_key
    left join performance_by_supplier as perf on s.supplier_key = perf.supplier_key
    left join price_by_supplier as pb on s.supplier_key = pb.supplier_key
    where s.is_current and s.supplier_key > 0
)

select
    supplier_key,
    supplier_id,
    supplier_name,
    country,
    purchase_order_line_count,
    cancelled_line_count,
    ordered_amount_eur,
    purchase_spend_eur,
    otif_pct,
    on_time_delivery_pct,
    fill_rate_pct,
    avg_lead_time_days,
    lead_time_stddev_days,
    price_index_pct,
    quality_proxy_pct,
    -- Composite score, 0-100: reliability weighs most (OTIF is the single
    -- catalog metric combining on-time and in-full), quality and price share
    -- the remainder. NULL (no order history) sorts last via NULLS LAST,
    -- never coerced to 0 -- a supplier with no orders isn't "the worst
    -- supplier," it's simply unranked.
    case
        when otif_pct is not null then
            50 * otif_pct
            + 25 * quality_proxy_pct
            + 25 * least(100.0 / nullif(price_index_pct, 0), 1.5) / 1.5
    end as overall_score,
    rank() over (
        order by
            case
                when otif_pct is not null then
                    50 * otif_pct
                    + 25 * quality_proxy_pct
                    + 25 * least(100.0 / nullif(price_index_pct, 0), 1.5) / 1.5
            end desc nulls last
    ) as overall_rank,
    current_timestamp as loaded_at
from scored
