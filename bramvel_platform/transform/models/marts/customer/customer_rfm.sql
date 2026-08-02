{{ config(materialized='table') }}

-- Grain: one row per customer_id currently in dim_customer (real members,
-- is_current). Snapshotted as of history_end (2025-12-31, "current date for
-- analysis" per docs/business/parameters.md). Feeds the base-health/RFM tab
-- and is CLV's own input table (projects/EATP-012/src/clv).
--
-- Type 2 identity-resolution note: 91% of customers (13,656 of 15,000 at
-- `dev` scale) carry more than one dim_customer version -- a loyalty-tier,
-- registration-channel or consent change reversions the Type 2 surrogate
-- key (customer_key), per dim_customer.sql's change-flag logic.
-- fact_sales_transaction.customer_key is set to whichever version was
-- current *at transaction time*, so a customer's purchase history is
-- genuinely split across several customer_key values -- verified against
-- the built warehouse (e.g. one sample customer has purchases posted
-- against 3 different customer_key values, one per version). Joining only
-- to the current version's customer_key -- the pattern every other mart in
-- this warehouse uses, since none of them aggregate at customer grain --
-- would silently drop most customers' lifetime history. This mart resolves
-- identity through customer_id across every version before aggregating,
-- then attaches the current version's descriptive attributes.

with as_of as (
    select cast('{{ var("history_end") }}' as date) as as_of_date
),

customer_versions as (
    select customer_key, customer_id
    from {{ ref('dim_customer') }}
    where customer_key > 0
),

txns as (
    select
        cv.customer_id,
        d.calendar_date,
        t.net_sales_amount_eur,
        t.cost_amount_eur
    from {{ ref('fact_sales_transaction') }} as t
    inner join customer_versions as cv on t.customer_key = cv.customer_key
    inner join {{ ref('dim_date') }} as d on t.date_key = d.date_key
),

lifetime as (
    select
        customer_id,
        max(calendar_date) as last_purchase_date,
        count(*) as transactions_lifetime,
        sum(net_sales_amount_eur) as net_sales_lifetime_eur
    from txns
    group by 1
),

trailing_12mo as (
    select
        txns.customer_id,
        count(*) as transactions_12mo,
        sum(txns.net_sales_amount_eur) as net_sales_12mo_eur,
        sum(txns.cost_amount_eur) as cost_12mo_eur
    from txns, as_of
    where txns.calendar_date > as_of.as_of_date - interval 12 month
        and txns.calendar_date <= as_of.as_of_date
    group by 1
),

trailing_90d as (
    select distinct txns.customer_id
    from txns, as_of
    where txns.calendar_date > as_of.as_of_date - interval 90 day
        and txns.calendar_date <= as_of.as_of_date
)

select
    c.customer_key,
    c.customer_id,
    c.country_code,
    coalesce(c.registration_channel, 'Unknown') as registration_channel,
    c.registration_date,
    date_trunc('month', c.registration_date) as registration_month,
    c.loyalty_tier,
    c.marketing_consent,
    l.last_purchase_date,
    case
        when l.last_purchase_date is not null
            then (select as_of_date from as_of) - l.last_purchase_date
    end as recency_days,
    coalesce(l.transactions_lifetime, 0) as transactions_lifetime,
    coalesce(l.net_sales_lifetime_eur, 0) as net_sales_lifetime_eur,
    coalesce(t.transactions_12mo, 0) as transactions_12mo,
    coalesce(t.net_sales_12mo_eur, 0) as net_sales_12mo_eur,
    coalesce(t.cost_12mo_eur, 0) as cost_12mo_eur,
    case
        when coalesce(t.net_sales_12mo_eur, 0) > 0
            then (t.net_sales_12mo_eur - t.cost_12mo_eur) / t.net_sales_12mo_eur
    end as gross_margin_pct_12mo,
    (a.customer_id is not null) as is_active,
    current_timestamp as loaded_at
from {{ ref('dim_customer') }} as c
left join lifetime as l on c.customer_id = l.customer_id
left join trailing_12mo as t on c.customer_id = t.customer_id
left join trailing_90d as a on c.customer_id = a.customer_id
where c.is_current and c.customer_key > 0
