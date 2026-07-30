-- Grain: one employee version. Type 2 on department_id, position,
-- employment_type (the catalog's "position and grade" note — the source has
-- no separate grade field, so position carries that history). base_salary_eur
-- is Type 1 (latest known value); it also feeds fact_employee_snapshot as a
-- monthly measure, where its month-by-month history actually lives.

with monthly as (
    select
        employee_id,
        employee_name,
        department_id,
        position,
        employment_type,
        base_salary_eur,
        extract_month,
        _source_system
    from {{ ref('stg_hris__employee') }}
),

change_flags as (
    select
        *,
        case
            when
                lag(department_id) over w is distinct from department_id
                or lag(position) over w is distinct from position
                or lag(employment_type) over w is distinct from employment_type
                then 1
            else 0
        end as is_change
    from monthly
    window w as (partition by employee_id order by extract_month)
),

versioned as (
    select
        *,
        sum(is_change) over (
            partition by employee_id order by extract_month
            rows between unbounded preceding and current row
        ) as version_number
    from change_flags
),

grouped as (
    select
        employee_id,
        version_number,
        min(extract_month) as valid_from,
        arg_max(employee_name, extract_month) as employee_name,
        arg_max(department_id, extract_month) as department_id,
        arg_max(position, extract_month) as position,
        arg_max(employment_type, extract_month) as employment_type,
        arg_max(base_salary_eur, extract_month) as base_salary_eur,
        arg_max(_source_system, extract_month) as source_system
    from versioned
    group by employee_id, version_number
),

with_bounds as (
    select
        *,
        max(version_number) over (partition by employee_id) as max_version,
        lead(valid_from) over (partition by employee_id order by version_number) as next_valid_from
    from grouped
),

real_members as (
    select
        {{ surrogate_key(['employee_id', 'version_number']) }} as employee_key,
        employee_id,
        employee_name,
        department_id,
        position,
        employment_type,
        base_salary_eur,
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
        key as employee_key,
        label as employee_id,
        label as employee_name,
        cast(null as varchar) as department_id,
        cast(null as varchar) as position,
        cast(null as varchar) as employment_type,
        cast(null as decimal(14, 2)) as base_salary_eur,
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
