{{ config(materialized='table') }}

-- Grain: one row per current supplier (dim_supplier.is_current, real
-- members only), snapshotted as of history_end (2025-12-31, the same
-- "current date for analysis" used across every other project). Feeds the
-- Payables tab: open/overdue/paid position and Days Payable Outstanding
-- inputs. Covers all 2,840 active suppliers, including those with zero
-- invoices (every column 0/NULL) -- same precedent as EATP-010's
-- procurement_supplier_scorecard.

with as_of as (
    select cast('{{ var("history_end") }}' as date) as as_of_date
),

invoices as (
    select
        f.supplier_key,
        f.invoice_amount_eur,
        f.payment_status,
        dd.calendar_date as due_date,
        di.calendar_date as invoice_date
    from {{ ref('fact_ap_invoice') }} as f
    inner join {{ ref('dim_date') }} as dd on f.due_date_key = dd.date_key
    inner join {{ ref('dim_date') }} as di on f.invoice_date_key = di.date_key
),

agg as (
    select
        i.supplier_key,
        count(*) as invoice_count,
        sum(i.invoice_amount_eur) as total_invoice_amount_eur,
        count(*) filter (where i.payment_status = 'OPEN') as open_invoice_count,
        sum(i.invoice_amount_eur) filter (where i.payment_status = 'OPEN') as open_invoice_amount_eur,
        count(*) filter (where i.payment_status = 'OPEN' and i.due_date < (select as_of_date from as_of))
            as overdue_invoice_count,
        sum(i.invoice_amount_eur)
            filter (where i.payment_status = 'OPEN' and i.due_date < (select as_of_date from as_of))
            as overdue_invoice_amount_eur,
        count(*) filter (where i.payment_status = 'PAID') as paid_invoice_count,
        sum(i.invoice_amount_eur) filter (where i.payment_status = 'PAID') as paid_invoice_amount_eur
    from invoices as i
    group by 1
)

select
    s.supplier_key,
    s.supplier_id,
    s.supplier_name,
    s.country,
    coalesce(a.invoice_count, 0) as invoice_count,
    coalesce(a.total_invoice_amount_eur, 0) as total_invoice_amount_eur,
    coalesce(a.open_invoice_count, 0) as open_invoice_count,
    coalesce(a.open_invoice_amount_eur, 0) as open_invoice_amount_eur,
    coalesce(a.overdue_invoice_count, 0) as overdue_invoice_count,
    coalesce(a.overdue_invoice_amount_eur, 0) as overdue_invoice_amount_eur,
    coalesce(a.paid_invoice_count, 0) as paid_invoice_count,
    coalesce(a.paid_invoice_amount_eur, 0) as paid_invoice_amount_eur,
    current_timestamp as loaded_at
from {{ ref('dim_supplier') }} as s
left join agg as a on s.supplier_key = a.supplier_key
where s.is_current and s.supplier_key > 0
