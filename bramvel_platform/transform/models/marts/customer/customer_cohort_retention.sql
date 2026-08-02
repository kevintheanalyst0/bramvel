{{ config(materialized='table') }}

-- Grain: one row per (registration month, months since registration).
-- Cohorts start at 2021-01, not the full 2015-2025 registration range
-- customer_rfm covers -- docs/business/parameters.md: transaction history
-- only starts 2021-01-01, so month-zero (and every early-tenure month)
-- behaviour for a customer registered earlier than that is not observable
-- in this warehouse. Registrants before 2021-01 (8,203 of 15,000, 55% at
-- `dev` scale) are out of scope for this table specifically -- they are
-- still counted in every other customer_rfm-based view. See
-- projects/EATP-012/README.md.
--
-- Same Type 2 identity-resolution note as customer_rfm.sql: a customer's
-- transactions are spread across several dim_customer.customer_key values
-- (one per loyalty-tier/consent/channel version) -- resolved here via
-- customer_id, not customer_key, before aggregating.

with cohort as (
    select
        customer_id,
        date_trunc('month', registration_date) as registration_month
    from {{ ref('dim_customer') }}
    where customer_key > 0
        and is_current
        and registration_date >= cast('{{ var("history_start") }}' as date)
),

customer_versions as (
    select customer_key, customer_id
    from {{ ref('dim_customer') }}
    where customer_key > 0
),

activity as (
    select distinct
        cv.customer_id,
        date_trunc('month', d.calendar_date) as activity_month
    from {{ ref('fact_sales_transaction') }} as t
    inner join customer_versions as cv on t.customer_key = cv.customer_key
    inner join {{ ref('dim_date') }} as d on t.date_key = d.date_key
),

calendar_months as (
    select distinct date_trunc('month', calendar_date) as activity_month
    from {{ ref('dim_date') }}
    where calendar_date between cast('{{ var("history_start") }}' as date)
        and cast('{{ var("history_end") }}' as date)
),

-- the denominator grid: every cohort customer x every calendar month from
-- their registration month through history_end.
cohort_months as (
    select
        cohort.customer_id,
        cohort.registration_month,
        calendar_months.activity_month,
        date_diff('month', cohort.registration_month, calendar_months.activity_month)
            as months_since_registration
    from cohort
    inner join calendar_months on calendar_months.activity_month >= cohort.registration_month
)

select
    cm.registration_month,
    cm.months_since_registration,
    count(distinct cm.customer_id) as cohort_size,
    count(distinct a.customer_id) as active_customers,
    count(distinct a.customer_id) / nullif(count(distinct cm.customer_id), 0) as retention_pct,
    current_timestamp as loaded_at
from cohort_months as cm
left join activity as a
    on cm.customer_id = a.customer_id and cm.activity_month = a.activity_month
group by 1, 2
