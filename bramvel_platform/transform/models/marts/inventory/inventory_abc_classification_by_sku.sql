{{ config(materialized='table') }}

-- Grain: one row per current SKU (dim_product.is_current). ABC
-- classification by revenue contribution is in EATP-009's charter scope but
-- has no formula in docs/catalogs/kpi-catalog.md or docs/catalogs/
-- glossary.md, so this uses the standard Pareto convention (EATP-009 design
-- decision): rank every current SKU by full-history Net Sales descending,
-- classify by cumulative revenue share -- A up to 80%, B up to 95%, C the
-- remainder, including SKUs with zero recorded sales (they sort last and
-- land in C). This covers 100% of current SKUs, not just SKUs with sales,
-- per the charter's acceptance criterion.

with product_sales as (
    select
        product_key,
        sum(net_sales_amount_eur) as net_sales_amount_eur
    from {{ ref('fact_sales_line') }}
    group by product_key
),

current_products as (
    select product_key
    from {{ ref('dim_product') }}
    where is_current and product_key > 0
),

ranked as (
    select
        cp.product_key,
        coalesce(ps.net_sales_amount_eur, 0) as net_sales_amount_eur,
        row_number() over (
            order by coalesce(ps.net_sales_amount_eur, 0) desc, cp.product_key
        ) as revenue_rank,
        sum(coalesce(ps.net_sales_amount_eur, 0)) over (
            order by coalesce(ps.net_sales_amount_eur, 0) desc, cp.product_key
            rows between unbounded preceding and current row
        ) / nullif(sum(coalesce(ps.net_sales_amount_eur, 0)) over (), 0) as cumulative_revenue_pct
    from current_products as cp
    left join product_sales as ps on cp.product_key = ps.product_key
)

select
    product_key,
    net_sales_amount_eur,
    revenue_rank,
    coalesce(cumulative_revenue_pct, 1.0) as cumulative_revenue_pct,
    case
        when coalesce(cumulative_revenue_pct, 1.0) <= 0.80 then 'A'
        when coalesce(cumulative_revenue_pct, 1.0) <= 0.95 then 'B'
        else 'C'
    end as abc_class,
    current_timestamp as loaded_at
from ranked
