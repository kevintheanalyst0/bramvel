-- docs/engineering/data-quality.md, Accuracy dimension: variance vs. source
-- control total, threshold <= 0.01%. stg is a lossless typed/renamed copy of
-- raw (etl.md: stg does casting and dedup only, no business logic), so its
-- sum is the source control total for debit_amount_eur.

with stg_total as (
    select sum(debit_amount_eur) as total_amount
    from {{ ref('stg_erp__gl_entry') }}
),

core_total as (
    select sum(debit_amount_eur) as total_amount
    from {{ ref('fact_gl_entry') }}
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
    / nullif(abs(stg_total.total_amount), 0) > 0.0001
