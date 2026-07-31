-- docs/engineering/data-quality.md, Consistency dimension: cross-table
-- reconciliation variance, threshold <= 0.1%. fact_sales_transaction is
-- aggregated directly from fact_sales_line (see fact_sales_transaction.sql)
-- — their net_sales_amount_local totals must reconcile.

with txn_total as (
    select sum(net_sales_amount_local) as total_amount
    from {{ ref('fact_sales_transaction') }}
),

line_total as (
    select sum(net_sales_amount_local) as total_amount
    from {{ ref('fact_sales_line') }}
)

select
    txn_total.total_amount as transaction_total_amount,
    line_total.total_amount as line_total_amount,
    abs(txn_total.total_amount - line_total.total_amount)
        / nullif(abs(line_total.total_amount), 0) as variance_pct
from txn_total
cross join line_total
where
    abs(txn_total.total_amount - line_total.total_amount)
    / nullif(abs(line_total.total_amount), 0) > 0.001
