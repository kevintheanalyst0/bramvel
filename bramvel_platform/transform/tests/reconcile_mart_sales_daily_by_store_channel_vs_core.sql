-- EATP-008 acceptance criterion: mart totals reconcile to core within EUR
-- 0.01. Checks both net sales and transaction count -- an empty result set
-- is a pass.

with mart as (
    select
        sum(net_sales_amount_eur) as net_sales_amount_eur,
        sum(transactions) as transactions
    from {{ ref('sales_daily_by_store_channel') }}
),

core as (
    select
        sum(net_sales_amount_eur) as net_sales_amount_eur,
        count(*) as transactions
    from {{ ref('fact_sales_transaction') }}
)

select
    mart.net_sales_amount_eur as mart_net_sales_amount_eur,
    core.net_sales_amount_eur as core_net_sales_amount_eur,
    abs(mart.net_sales_amount_eur - core.net_sales_amount_eur) as variance_eur,
    mart.transactions as mart_transactions,
    core.transactions as core_transactions
from mart
cross join core
where
    abs(mart.net_sales_amount_eur - core.net_sales_amount_eur) > 0.01
    or mart.transactions <> core.transactions
