-- docs/engineering/data-quality.md, Accuracy dimension: variance vs. source
-- control total, threshold <= 0.01%. stg is a lossless copy of raw for
-- amount_eur (see accuracy_gl_entry_debit_vs_stg.sql for the same reasoning).

with stg_total as (
    select sum(amount_eur) as total_amount
    from {{ ref('stg_erp__ap_invoice') }}
),

core_total as (
    select sum(invoice_amount_eur) as total_amount
    from {{ ref('fact_ap_invoice') }}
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
