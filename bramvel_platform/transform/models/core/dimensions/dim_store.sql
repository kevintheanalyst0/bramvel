-- Grain: one store version. Type 2. Single extract — source has no store
-- attribute history, so every store bootstraps as version 1, current.
-- Source has no selling_area figure; omitted rather than invented.

with src as (
    select
        store_id,
        store_format,
        country_code,
        opened_year,
        make_date(opened_year, 1, 1) as opened_date,
        _source_system
    from {{ ref('stg_reference__store') }}
),

real_members as (
    select
        {{ surrogate_key(['store_id']) }} as store_key,
        store_id,
        store_format,
        country_code,
        opened_date,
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
        key as store_key,
        label as store_id,
        label as store_format,
        cast(null as varchar) as country_code,
        cast(null as date) as opened_date,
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
