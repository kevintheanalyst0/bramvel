{{ config(materialized='table') }}

-- Grain: one row per store, calendar month. Feeds the Incident Impact tab's
-- correlation view (charter: "Correlation of operational failures with sales
-- impact") -- same two-CTE-full-outer-join shape as
-- marts/hr/hr_labour_cost_vs_sales_store_ops.sql, but no scale correction is
-- needed here: fact_shipment and fact_sales_line are both scaled by the same
-- profile factor (docs/business/parameters.md's scaling rule), unlike
-- fact_employee_snapshot, which is generated unscaled.
--
-- Store-level only, not company-wide: fact_service_case carries no store_key
-- (docs/domains/customer-service.md notes case-to-transaction linkage
-- succeeds only ~71% of the time, too lossy a join to attribute a case to a
-- store reliably) -- the customer-service side of "operational failures" is
-- correlated against sales at country grain instead, computed live through
-- the semantic resolver in the app (both cases and net_sales already support
-- a geography.country dimension), not duplicated into a mart table here.
--
-- deliveries are legs with destination_type = 'store' -- the DC-to-RW
-- internal hop is excluded, same receiver-facing scoping as
-- on_time_delivery_pct_logistics / perfect_order_rate_pct.

with deliveries as (
    select
        f.store_key,
        d.year,
        d.month,
        count(*) as shipment_count,
        count(*) filter (where f.status = 'FAILED') as failed_count,
        count(*) filter (
            where f.delivery_date_key is not null
            and f.delivery_date_key <= f.promised_delivery_date_key
        ) as on_time_count,
        count(*) filter (
            where f.delivery_date_key is not null
            and f.delivery_date_key <= f.promised_delivery_date_key
            and f.is_complete
            and f.is_undamaged
        ) as perfect_order_count
    from {{ ref('fact_shipment') }} as f
    inner join {{ ref('dim_date') }} as d on f.dispatch_date_key = d.date_key
    where f.destination_type = 'store'
    group by f.store_key, d.year, d.month
),

store_sales as (
    select
        f.store_key,
        d.year,
        d.month,
        sum(f.net_sales_amount_eur) as net_sales_eur,
        count(distinct f.sales_transaction_key) as transactions
    from {{ ref('fact_sales_line') }} as f
    inner join {{ ref('dim_date') }} as d on f.date_key = d.date_key
    where f.store_key <> -2
    group by f.store_key, d.year, d.month
)

select
    coalesce(dl.store_key, ss.store_key) as store_key,
    coalesce(dl.year, ss.year) as year,
    coalesce(dl.month, ss.month) as month,
    coalesce(dl.shipment_count, 0) as shipment_count,
    coalesce(dl.failed_count, 0) as failed_count,
    coalesce(dl.on_time_count, 0) as on_time_count,
    coalesce(dl.perfect_order_count, 0) as perfect_order_count,
    coalesce(ss.net_sales_eur, 0) as net_sales_eur,
    coalesce(ss.transactions, 0) as transactions,
    current_timestamp as loaded_at
from deliveries as dl
full outer join store_sales as ss
    on dl.store_key = ss.store_key and dl.year = ss.year and dl.month = ss.month
