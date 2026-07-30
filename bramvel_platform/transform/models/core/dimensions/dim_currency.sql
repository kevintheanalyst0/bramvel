-- Grain: one row per currency. Type 1.

with src as (
    select
        currency_code,
        currency_name,
        is_reporting_currency,
        _source_system
    from {{ ref('stg_reference__currency') }}
),

real_members as (
    select
        {{ surrogate_key(['currency_code']) }} as currency_key,
        currency_code as currency_id,
        currency_code,
        currency_name,
        is_reporting_currency,
        false as is_inferred,
        current_timestamp as loaded_at,
        _source_system as source_system
    from src
),

special_members as (
    select
        key as currency_key,
        label as currency_id,
        label as currency_code,
        label as currency_name,
        false as is_reporting_currency,
        false as is_inferred,
        current_timestamp as loaded_at,
        'system' as source_system
    from (select -1 as key, 'Unknown' as label union all select -2, 'Not Applicable')
)

select * from real_members
union all
select * from special_members
