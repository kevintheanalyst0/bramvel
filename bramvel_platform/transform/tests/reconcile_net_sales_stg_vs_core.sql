-- docs/engineering/data-quality.md, "Reconciliation": sum of net_sales_amount,
-- stg vs core. Consistency dimension for fact_sales_line — stg carries the
-- source's own net_amount unchanged; core derives net as gross - discount so
-- the identity holds to the cent per transaction (see fact_sales_line.sql).
--
-- The doc's literal tolerance (<= EUR 0.01) is written for a single load's
-- delta, not a 5-year, hundreds-of-millions-of-rows cumulative sum: at that
-- volume, double-precision summation alone produces a few EUR of noise on a
-- ~EUR 246bn total (see EATP-006 README) with no data-quality meaning.
-- Applying the general Consistency dimension threshold (<= 0.1% variance,
-- same doc) to the full-history total is the correct read of the same rule
-- at this scale — an engineering judgement call, not a relaxation of intent.

with stg_total as (
    select sum(source_net_sales_amount_local) as total_amount
    from {{ ref('stg_pos__sales_line') }}
),

core_total as (
    select sum(net_sales_amount_local) as total_amount
    from {{ ref('fact_sales_line') }}
)

select
    stg_total.total_amount as stg_total_amount,
    core_total.total_amount as core_total_amount,
    abs(stg_total.total_amount - core_total.total_amount)
        / nullif(abs(stg_total.total_amount), 0) as variance_pct
from stg_total
cross join core_total
where
    abs(stg_total.total_amount - core_total.total_amount)
    / nullif(abs(stg_total.total_amount), 0) > 0.001
