-- Grain: one department version. Type 2. Single extract, same bootstrap
-- note as dim_store.

with src as (
    select
        department_id,
        department_group,
        department_name,
        country_code,
        store_format,
        warehouse_id,
        _source_system
    from {{ ref('stg_hris__department') }}
),

real_members as (
    select
        {{ surrogate_key(['department_id']) }} as department_key,
        department_id,
        department_group,
        department_name,
        country_code,
        store_format,
        warehouse_id,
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
        key as department_key,
        label as department_id,
        label as department_group,
        label as department_name,
        cast(null as varchar) as country_code,
        cast(null as varchar) as store_format,
        cast(null as varchar) as warehouse_id,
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
