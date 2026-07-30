-- Grain: one SKU version. Type 2 on category, subcategory_id, brand_name,
-- is_private_label, pos_category (per the catalog note) — reconstructed by
-- diffing the monthly product-master snapshots the source publishes.
-- base_price_eur and description are Type 1 (latest known value only):
-- price already flows through fact_sales_line at transaction time, so
-- versioning the dimension on every price change (2-4x/SKU/year) would
-- multiply history for no analytical gain the catalog asks for.

with monthly as (
    select
        product_id,
        product_name,
        category,
        subcategory_id,
        brand_name,
        is_private_label,
        pos_category,
        base_price_eur,
        description,
        extract_month,
        _source_system
    from {{ ref('stg_erp__product') }}
),

change_flags as (
    select
        *,
        case
            when
                lag(category) over w is distinct from category
                or lag(subcategory_id) over w is distinct from subcategory_id
                or lag(brand_name) over w is distinct from brand_name
                or lag(is_private_label) over w is distinct from is_private_label
                or lag(pos_category) over w is distinct from pos_category
                then 1
            else 0
        end as is_change
    from monthly
    window w as (partition by product_id order by extract_month)
),

versioned as (
    select
        *,
        sum(is_change) over (
            partition by product_id order by extract_month
            rows between unbounded preceding and current row
        ) as version_number
    from change_flags
),

grouped as (
    select
        product_id,
        version_number,
        min(extract_month) as valid_from,
        arg_max(product_name, extract_month) as product_name,
        arg_max(category, extract_month) as category,
        arg_max(subcategory_id, extract_month) as subcategory_id,
        arg_max(brand_name, extract_month) as brand_name,
        arg_max(is_private_label, extract_month) as is_private_label,
        arg_max(pos_category, extract_month) as pos_category,
        arg_max(base_price_eur, extract_month) as base_price_eur,
        arg_max(description, extract_month) as description,
        arg_max(_source_system, extract_month) as source_system
    from versioned
    group by product_id, version_number
),

with_bounds as (
    select
        *,
        max(version_number) over (partition by product_id) as max_version,
        lead(valid_from) over (partition by product_id order by version_number) as next_valid_from
    from grouped
),

real_members as (
    select
        {{ surrogate_key(['product_id', 'version_number']) }} as product_key,
        product_id,
        product_name,
        category,
        subcategory_id,
        brand_name,
        is_private_label,
        pos_category,
        base_price_eur,
        description,
        valid_from,
        coalesce(next_valid_from - interval 1 day, date '9999-12-31') as valid_to,
        version_number = max_version as is_current,
        version_number,
        false as is_inferred,
        current_timestamp as loaded_at,
        source_system
    from with_bounds
),

special_members as (
    select
        key as product_key,
        label as product_id,
        label as product_name,
        cast(null as varchar) as category,
        cast(null as varchar) as subcategory_id,
        cast(null as varchar) as brand_name,
        false as is_private_label,
        cast(null as varchar) as pos_category,
        cast(null as decimal(14, 2)) as base_price_eur,
        cast(null as varchar) as description,
        cast('{{ var("history_start") }}' as date) as valid_from,
        cast('9999-12-31' as date) as valid_to,
        true as is_current,
        1 as version_number,
        false as is_inferred,
        current_timestamp as loaded_at,
        'system' as source_system
    from (select -1 as key, 'Unknown' as label union all select -2, 'Not Applicable')
)

select * from real_members
union all
select * from special_members
