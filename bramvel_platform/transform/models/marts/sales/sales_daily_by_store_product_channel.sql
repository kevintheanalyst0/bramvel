-- Grain: one row per day, store, product, sales channel, promotion flag.
--
-- Deliberately excludes transaction-count metrics (Transactions, Average
-- Ticket, Units per Transaction, Lines per Transaction): a transaction
-- spanning several products would be double-counted if
-- COUNT(DISTINCT sales_transaction_key) were grouped down to product grain.
-- Those metrics live in sales_daily_by_store_channel instead, built from
-- fact_sales_transaction (already one row per transaction, no fan-out risk).
--
-- promotion_key is part of the grain (-1 promoted / -2 not promoted, per
-- fact_sales_line -- dim_promotion carries no real attributes, see EATP-001
-- Limitations) so "promotional versus base sales" is a plain GROUP BY, not a
-- second set of stored columns duplicating net_sales_amount_eur.
--
-- Weekly and monthly views are not separate physical tables: the same rows,
-- rolled up through dim_date's week/month attributes, are correct because a
-- transaction never spans more than one day -- declaring the grain twice
-- would violate "grain is declared once" (docs/architecture/platform.md).

select
    date_key,
    store_key,
    product_key,
    sales_channel_key,
    promotion_key,
    sum(sold_quantity) as sold_quantity,
    sum(gross_sales_amount_eur) as gross_sales_amount_eur,
    sum(discount_amount_eur) as discount_amount_eur,
    sum(net_sales_amount_eur) as net_sales_amount_eur,
    sum(cost_amount_eur) as cost_amount_eur,
    current_timestamp as loaded_at
from {{ ref('fact_sales_line') }}
group by date_key, store_key, product_key, sales_channel_key, promotion_key
