-- Grain: one location version. Type 2. Single extract, same bootstrap note
-- as dim_store.

with src as (
    select
        warehouse_id,
        warehouse_type,
        country_code,
        _source_system
    from {{ ref('stg_reference__warehouse') }}
),

real_members as (
    select
        {{ surrogate_key(['warehouse_id']) }} as warehouse_key,
        warehouse_id,
        warehouse_type,
        country_code,
        cast('{{ var("history_start") }}' as date) as valid_from,
        cast('9999-12-31' as date) as valid_to,
        true as is_current,
        1 as version_number,
        false as is_inferred,
        current_timestamp as loaded_at,
        _source_system as source_system
    from src
),

special_members as (
    select
        key as warehouse_key,
        label as warehouse_id,
        label as warehouse_type,
        cast(null as varchar) as country_code,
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
