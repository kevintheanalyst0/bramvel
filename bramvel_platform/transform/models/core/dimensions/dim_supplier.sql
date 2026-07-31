-- Grain: one supplier version. Type 2. Single extract — source has no
-- payment_terms or lead_time fields (aspirational in the catalog note);
-- carries only the attributes the source actually has. otif_rate is kept as
-- a Type 2 attribute since supplier reliability is exactly the kind of
-- change that should be visible in history.
--
-- Deduplicated per EATP-005 (MDM): any supplier_id EATP-005's matching
-- engine flagged as a non-canonical duplicate (mdm_supplier_crosswalk.
-- is_canonical = false) is excluded here. Expected to be a no-op at the
-- generator's current behaviour — see
-- projects/EATP-005/src/matching/supplier_matching.py — kept for structural
-- symmetry with dim_customer and to hold if the generator ever starts
-- injecting a duplicate-supplier defect.

with src as (
    select
        supplier_id,
        supplier_name,
        country,
        address,
        otif_rate,
        _source_system
    from {{ ref('stg_erp__supplier') }}
    where supplier_id not in (
        select source_supplier_id
        from {{ ref('mdm_supplier_crosswalk') }}
        where not is_canonical
    )
),

real_members as (
    select
        {{ surrogate_key(['supplier_id']) }} as supplier_key,
        supplier_id,
        supplier_name,
        country,
        address,
        otif_rate,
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
        key as supplier_key,
        label as supplier_id,
        label as supplier_name,
        cast(null as varchar) as country,
        cast(null as varchar) as address,
        cast(null as double) as otif_rate,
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
