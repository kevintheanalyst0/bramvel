-- EATP-008 acceptance criterion: mart totals reconcile to core within EUR
-- 0.01. Returns any row where the two totals disagree by more than that --
-- an empty result set is a pass, per dbt's singular test convention.

with mart as (
    select sum(net_sales_amount_eur) as net_sales_amount_eur
    from {{ ref('sales_daily_by_store_product_channel') }}
),

core as (
    select sum(net_sales_amount_eur) as net_sales_amount_eur
    from {{ ref('fact_sales_line') }}
)

select
    mart.net_sales_amount_eur as mart_net_sales_amount_eur,
    core.net_sales_amount_eur as core_net_sales_amount_eur,
    abs(mart.net_sales_amount_eur - core.net_sales_amount_eur) as variance_eur
from mart
cross join core
where abs(mart.net_sales_amount_eur - core.net_sales_amount_eur) > 0.01
