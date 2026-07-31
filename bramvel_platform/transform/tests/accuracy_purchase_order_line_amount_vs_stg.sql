-- docs/engineering/data-quality.md, Accuracy dimension: variance vs. source
-- control total, threshold <= 0.01%. core's ordered_amount_eur is
-- ordered_quantity x unit_cost_eur, both passed through unchanged from stg —
-- recomputing the control total the same way isolates the core model's own
-- arithmetic from any transcription error.

with stg_total as (
    select sum(ordered_quantity * unit_cost_eur) as total_amount
    from {{ ref('stg_erp__purchase_order_line') }}
),

core_total as (
    select sum(ordered_amount_eur) as total_amount
    from {{ ref('fact_purchase_order_line') }}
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
