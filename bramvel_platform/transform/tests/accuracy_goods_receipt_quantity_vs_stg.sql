-- docs/engineering/data-quality.md, Accuracy dimension: variance vs. source
-- control total, threshold <= 0.01%. No amount of its own on a goods receipt
-- (see fact_goods_receipt.sql) — received_quantity is the control-total
-- quantity to reconcile.

with stg_total as (
    select sum(received_quantity) as total_quantity
    from {{ ref('stg_wms__goods_receipt') }}
),

core_total as (
    select sum(received_quantity) as total_quantity
    from {{ ref('fact_goods_receipt') }}
)

select
    stg_total.total_quantity as stg_total_quantity,
    core_total.total_quantity as core_total_quantity,
    abs(stg_total.total_quantity - core_total.total_quantity)
        / nullif(abs(stg_total.total_quantity), 0) as variance_pct
from stg_total
cross join core_total
where
    abs(stg_total.total_quantity - core_total.total_quantity)
    / nullif(abs(stg_total.total_quantity), 0) > 0.0001
