-- Grain: one customer version. Type 2 on loyalty_tier, registration_channel,
-- marketing_consent, is_active (per the catalog note plus churn state) —
-- reconstructed by diffing the monthly customer-master snapshots. Duplicate
-- CRM/e-commerce registrations for the same physical person are resolved by
-- EATP-005 (MDM): every customer_id EATP-005's matching engine flagged as a
-- non-canonical duplicate (mdm_customer_crosswalk.is_canonical = false) is
-- excluded here entirely, so the golden (canonical) member's own snapshot
-- history is this customer's only source of Type 2 history. The one
-- attribute that can't just take the canonical member's own value —
-- marketing_consent, drawn independently per registration in the source —
-- is overridden below from mdm_customer_golden_attribute's conservative
-- (AND) rule. The merge itself is audited in mdm_customer_crosswalk, not
-- here — see that model for the "no customer merged without an audit
-- record" trail.

with monthly as (
    select
        customer_id,
        customer_name,
        email,
        phone,
        address,
        country_code,
        registration_channel,
        registration_date,
        loyalty_tier,
        marketing_consent,
        is_active,
        registration_source_system,
        extract_month,
        _source_system
    from {{ ref('stg_crm__customer') }}
    where customer_id not in (
        select source_customer_id
        from {{ ref('mdm_customer_crosswalk') }}
        where not is_canonical
    )
),

change_flags as (
    select
        *,
        case
            when
                lag(loyalty_tier) over w is distinct from loyalty_tier
                or lag(registration_channel) over w is distinct from registration_channel
                or lag(marketing_consent) over w is distinct from marketing_consent
                or lag(is_active) over w is distinct from is_active
                then 1
            else 0
        end as is_change
    from monthly
    window w as (partition by customer_id order by extract_month)
),

versioned as (
    select
        *,
        sum(is_change) over (
            partition by customer_id order by extract_month
            rows between unbounded preceding and current row
        ) as version_number
    from change_flags
),

grouped as (
    select
        customer_id,
        version_number,
        min(extract_month) as valid_from,
        arg_max(customer_name, extract_month) as customer_name,
        arg_max(email, extract_month) as email,
        arg_max(phone, extract_month) as phone,
        arg_max(address, extract_month) as address,
        arg_max(country_code, extract_month) as country_code,
        arg_max(registration_channel, extract_month) as registration_channel,
        arg_max(registration_date, extract_month) as registration_date,
        arg_max(loyalty_tier, extract_month) as loyalty_tier,
        arg_max(marketing_consent, extract_month) as marketing_consent,
        arg_max(is_active, extract_month) as is_active,
        arg_max(registration_source_system, extract_month) as registration_source_system,
        arg_max(_source_system, extract_month) as source_system
    from versioned
    group by customer_id, version_number
),

with_bounds as (
    select
        *,
        max(version_number) over (partition by customer_id) as max_version,
        lead(valid_from) over (partition by customer_id order by version_number) as next_valid_from
    from grouped
),

real_members as (
    select
        {{ surrogate_key(['with_bounds.customer_id', 'with_bounds.version_number']) }}
            as customer_key,
        with_bounds.customer_id,
        with_bounds.customer_name,
        with_bounds.email,
        with_bounds.phone,
        with_bounds.address,
        with_bounds.country_code,
        with_bounds.registration_channel,
        with_bounds.registration_date,
        with_bounds.loyalty_tier,
        coalesce(golden.marketing_consent, with_bounds.marketing_consent) as marketing_consent,
        with_bounds.is_active,
        with_bounds.registration_source_system,
        with_bounds.valid_from,
        coalesce(with_bounds.next_valid_from - interval 1 day, date '9999-12-31') as valid_to,
        with_bounds.version_number = with_bounds.max_version as is_current,
        with_bounds.version_number,
        false as is_inferred,
        current_timestamp as loaded_at,
        with_bounds.source_system
    from with_bounds
    left join
        {{ ref('mdm_customer_golden_attribute') }} as golden
        on with_bounds.customer_id = golden.golden_customer_id
),

special_members as (
    select
        key as customer_key,
        label as customer_id,
        label as customer_name,
        cast(null as varchar) as email,
        cast(null as varchar) as phone,
        cast(null as varchar) as address,
        cast(null as varchar) as country_code,
        cast(null as varchar) as registration_channel,
        cast(null as date) as registration_date,
        cast(null as varchar) as loyalty_tier,
        false as marketing_consent,
        false as is_active,
        cast(null as varchar) as registration_source_system,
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
