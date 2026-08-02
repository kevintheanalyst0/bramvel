{{ config(materialized='table') }}

-- Grain: one row per (department_group, country_code, tenure bucket), as of
-- the latest snapshot in the warehouse (2025-12-31, docs/business/
-- parameters.md "Current date for analysis"). A distribution is a
-- point-in-time view, unlike hr_workforce_by_department_month's monthly
-- trend, so this model is not repeated per month.
--
-- tenure_years uses the same dim_employee.valid_from proxy and the same
-- known left-censoring as average_tenure
-- (bramvel_platform/semantic/registry/hr.yaml) and
-- hr_tenure_cohort_survival.sql: anyone employed since the 2021-01-01
-- history start has valid_from clamped to that date, so the "5+ years"
-- bucket understates true tenure for that group -- it means "at least 5
-- years", not "exactly".

with latest_snapshot as (
    select employee_key, department_key
    from {{ ref('fact_employee_snapshot') }}
    where employee_key > 0
        and date_key = (select max(date_key) from {{ ref('fact_employee_snapshot') }})
),

emp as (
    select employee_key, valid_from
    from {{ ref('dim_employee') }}
    where employee_key > 0
),

dept as (
    select department_key, department_group, country_code
    from {{ ref('dim_department') }}
    where department_key > 0 and is_current
),

tenure as (
    select
        d.department_group,
        d.country_code,
        date_diff('day', e.valid_from, cast('{{ var("history_end") }}' as date)) / 365.25
            as tenure_years
    from latest_snapshot as ls
    inner join emp as e on ls.employee_key = e.employee_key
    inner join dept as d on ls.department_key = d.department_key
),

bucketed as (
    select
        department_group,
        country_code,
        case
            when tenure_years < 1 then '< 1 year'
            when tenure_years < 2 then '1-2 years'
            when tenure_years < 3 then '2-3 years'
            when tenure_years < 5 then '3-5 years'
            else '5+ years'
        end as tenure_bucket,
        tenure_years
    from tenure
)

select
    department_group,
    country_code,
    tenure_bucket,
    count(*) as employee_count,
    round(avg(tenure_years), 2) as avg_tenure_years_in_bucket,
    current_timestamp as loaded_at
from bucketed
group by 1, 2, 3
