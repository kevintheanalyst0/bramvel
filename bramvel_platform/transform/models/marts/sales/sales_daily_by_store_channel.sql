-- Grain: one row per day, store, sales channel.
--
-- Built from fact_sales_transaction (already one row per transaction, per
-- docs/catalogs/conformed-dimensions.md) rather than fact_sales_line, so
-- Transactions and every ratio built on it -- Average Ticket, Units per
-- Transaction, Lines per Transaction -- stay correct. Grouping
-- fact_sales_line down to product grain would double-count a transaction
-- across every product it touched; this table exists precisely to avoid
-- that fan-out (see sales_daily_by_store_product_channel).

select
    date_key,
    store_key,
    sales_channel_key,
    count(*) as transactions,
    sum(line_count) as sales_line_count,
    sum(sold_quantity) as sold_quantity,
    sum(gross_sales_amount_eur) as gross_sales_amount_eur,
    sum(discount_amount_eur) as discount_amount_eur,
    sum(net_sales_amount_eur) as net_sales_amount_eur,
    sum(cost_amount_eur) as cost_amount_eur,
    current_timestamp as loaded_at
from {{ ref('fact_sales_transaction') }}
group by date_key, store_key, sales_channel_key
