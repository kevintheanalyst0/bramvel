{{
    config(
        materialized='incremental',
        unique_key='employee_snapshot_key',
        incremental_strategy='delete+insert'
    )
}}

-- Grain: one row per employee, per month. Unscaled per parameters.md.
-- store_key is -1 (Unknown, not -2) for store_operations staff: departments
-- are grouped by country and format (86 groups, not 412 stores), so the
-- source cannot say which specific store an employee works at — the
-- concept applies, the identity just isn't captured. warehouse_key resolves
-- for DC/regional-warehouse departments via the department's own
-- warehouse_id; it does not apply anywhere else.

with emp as (
    select
        employee_id,
        employee_name,
        department_id,
        position,
        employment_type,
        base_salary_eur,
        extract_month,
        _source_system,
        _batch_id
    from {{ ref('stg_hris__employee') }}
    {% if is_incremental() %}
    where cast(strftime(extract_month, '%Y%m%d') as integer)
        >= (select coalesce(max(date_key), 0) - 40 from {{ this }})
    {% endif %}
),

dept as (
    select
        department_id,
        department_group,
        warehouse_id,
        country_code,
        valid_from,
        valid_to
    from {{ ref('dim_department') }}
)

select
    {{ surrogate_key(['e.employee_id', 'e.extract_month']) }} as employee_snapshot_key,
    cast(strftime(e.extract_month, '%Y%m%d') as integer) as date_key,
    coalesce(demp.employee_key, -1) as employee_key,
    coalesce(ddep.department_key, -1) as department_key,
    case
        when d.department_group = 'store_operations' then -1
        else -2
    end as store_key,
    case
        when d.department_group in ('distribution_centre', 'regional_warehouse')
            then coalesce(dwh.warehouse_key, -1)
        else -2
    end as warehouse_key,
    coalesce(dg.geography_key, -1) as geography_key,
    coalesce(dcur.currency_key, -1) as currency_key,
    e.position,
    e.employment_type,
    1 as headcount,
    round(e.base_salary_eur, 2) as base_salary_eur,
    current_timestamp as loaded_at,
    e._source_system as source_system,
    e._batch_id as batch_id
from emp as e
left join dept as d on e.department_id = d.department_id
left join {{ ref('dim_employee') }} as demp
    on e.employee_id = demp.employee_id
    and e.extract_month between demp.valid_from and demp.valid_to
left join {{ ref('dim_department') }} as ddep
    on e.department_id = ddep.department_id
    and e.extract_month between ddep.valid_from and ddep.valid_to
left join {{ ref('dim_warehouse') }} as dwh
    on d.warehouse_id = dwh.warehouse_id
    and e.extract_month between dwh.valid_from and dwh.valid_to
left join {{ ref('dim_geography') }} as dg
    on d.country_code = dg.country_code
left join {{ ref('dim_currency') }} as dcur
    on dcur.currency_code = 'EUR'
