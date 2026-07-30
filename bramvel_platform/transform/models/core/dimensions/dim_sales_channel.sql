-- Grain: one row per channel. Type 1. Controlled vocabulary maintained as a
-- seed (bramvel_platform/data/seeds/sales_channel.csv) — no source system
-- emits a channel master; only 3 of the 6 canonical channels appear in the
-- transactional data generated so far (see raw_channel_code).

with real_members as (
    select
        sales_channel_id as sales_channel_key,
        cast(sales_channel_id as varchar) as sales_channel_id,
        channel_name,
        raw_channel_code,
        false as is_inferred,
        current_timestamp as loaded_at,
        'seed' as source_system
    from {{ ref('sales_channel') }}
),

special_members as (
    select
        key as sales_channel_key,
        label as sales_channel_id,
        label as channel_name,
        cast(null as varchar) as raw_channel_code,
        false as is_inferred,
        current_timestamp as loaded_at,
        'system' as source_system
    from (select -1 as key, 'Unknown' as label union all select -2, 'Not Applicable')
)

select * from real_members
union all
select * from special_members
