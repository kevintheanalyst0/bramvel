{{ config(materialized='table') }}

-- Grain: one row per (registration_channel, current_channel) pair --
-- customers grouped by how they joined the loyalty programme
-- (dim_customer.registration_channel: app/store/web) vs. the sales channel
-- (dim_sales_channel: Store/Web/App/Click&Collect/Marketplace/Telesales)
-- where they generated the most net sales in the trailing 12 months
-- (2025), or 'Inactive' if none. Feeds the channel-migration Sankey. Same
-- customer_id identity-resolution note as customer_rfm.sql.

with as_of as (
    select cast('{{ var("history_end") }}' as date) as as_of_date
),

customer_versions as (
    select customer_key, customer_id
    from {{ ref('dim_customer') }}
    where customer_key > 0
),

txns_12mo as (
    select
        cv.customer_id,
        sc.channel_name,
        t.net_sales_amount_eur
    from {{ ref('fact_sales_transaction') }} as t
    inner join customer_versions as cv on t.customer_key = cv.customer_key
    inner join {{ ref('dim_date') }} as d on t.date_key = d.date_key
    inner join {{ ref('dim_sales_channel') }} as sc on t.sales_channel_key = sc.sales_channel_key
    cross join as_of
    where d.calendar_date > as_of.as_of_date - interval 12 month
        and d.calendar_date <= as_of.as_of_date
),

channel_totals as (
    select customer_id, channel_name, sum(net_sales_amount_eur) as net_sales_eur
    from txns_12mo
    group by 1, 2
),

ranked as (
    select
        customer_id,
        channel_name,
        net_sales_eur,
        row_number() over (partition by customer_id order by net_sales_eur desc) as rnk
    from channel_totals
),

current_channel as (
    select customer_id, channel_name as current_channel, net_sales_eur as net_sales_12mo_eur
    from ranked
    where rnk = 1
)

select
    coalesce(c.registration_channel, 'Unknown') as registration_channel,
    coalesce(cc.current_channel, 'Inactive') as current_channel,
    count(*) as customer_count,
    sum(coalesce(cc.net_sales_12mo_eur, 0)) as net_sales_12mo_eur,
    current_timestamp as loaded_at
from {{ ref('dim_customer') }} as c
left join current_channel as cc on c.customer_id = cc.customer_id
where c.is_current and c.customer_key > 0
group by 1, 2
