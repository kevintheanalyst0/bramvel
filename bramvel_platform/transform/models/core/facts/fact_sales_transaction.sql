{{
    config(
        materialized='incremental',
        unique_key='sales_transaction_key',
        incremental_strategy='delete+insert'
    )
}}

-- Grain: one row per receipt or order. Aggregated from fact_sales_line
-- (rather than recomputed from stg) so currency conversion and cost lookup
-- stay in exactly one place.

with lines as (
    select
        sales_transaction_key,
        date_key,
        customer_key,
        store_key,
        geography_key,
        sales_channel_key,
        currency_key,
        transaction_number,
        sold_quantity,
        gross_sales_amount_local,
        discount_amount_local,
        net_sales_amount_local,
        tax_amount_local,
        cost_amount_local,
        gross_sales_amount_eur,
        discount_amount_eur,
        net_sales_amount_eur,
        tax_amount_eur,
        cost_amount_eur,
        source_system,
        batch_id
    from {{ ref('fact_sales_line') }}
    {% if is_incremental() %}
    where date_key >= (select coalesce(max(date_key), 0) - 7 from {{ this }})
    {% endif %}
)

select
    sales_transaction_key,
    any_value(date_key) as date_key,
    any_value(customer_key) as customer_key,
    any_value(store_key) as store_key,
    any_value(geography_key) as geography_key,
    any_value(sales_channel_key) as sales_channel_key,
    any_value(currency_key) as currency_key,
    any_value(transaction_number) as transaction_number,
    count(*) as line_count,
    sum(sold_quantity) as sold_quantity,
    sum(gross_sales_amount_local) as gross_sales_amount_local,
    sum(discount_amount_local) as discount_amount_local,
    sum(net_sales_amount_local) as net_sales_amount_local,
    sum(tax_amount_local) as tax_amount_local,
    sum(cost_amount_local) as cost_amount_local,
    sum(gross_sales_amount_eur) as gross_sales_amount_eur,
    sum(discount_amount_eur) as discount_amount_eur,
    sum(net_sales_amount_eur) as net_sales_amount_eur,
    sum(tax_amount_eur) as tax_amount_eur,
    sum(cost_amount_eur) as cost_amount_eur,
    current_timestamp as loaded_at,
    any_value(source_system) as source_system,
    any_value(batch_id) as batch_id
from lines
group by sales_transaction_key
