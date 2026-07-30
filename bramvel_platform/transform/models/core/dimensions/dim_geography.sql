-- Grain: one row per country. Type 1.
-- Deviation from the catalog: dim_geography is documented at
-- country -> region -> province -> city -> postal code grain (~9,400 rows).
-- No source system generates that hierarchy — geography.csv only carries
-- country-level attributes. Building the finer levels would mean inventing
-- geographic data backed by nothing, which the synthetic-data contract
-- forbids. Built here at country grain (6 rows); see schema.yml.

with src as (
    select
        country_code,
        country_name,
        currency_code,
        store_count,
        market_entry_year,
        _source_system
    from {{ ref('stg_reference__geography') }}
),

real_members as (
    select
        {{ surrogate_key(['country_code']) }} as geography_key,
        country_code as geography_id,
        country_code,
        country_name,
        currency_code,
        store_count,
        market_entry_year,
        false as is_inferred,
        current_timestamp as loaded_at,
        _source_system as source_system
    from src
),

special_members as (
    select
        key as geography_key,
        label as geography_id,
        label as country_code,
        label as country_name,
        cast(null as varchar) as currency_code,
        cast(null as integer) as store_count,
        cast(null as integer) as market_entry_year,
        false as is_inferred,
        current_timestamp as loaded_at,
        'system' as source_system
    from (select -1 as key, 'Unknown' as label union all select -2, 'Not Applicable')
)

select * from real_members
union all
select * from special_members
