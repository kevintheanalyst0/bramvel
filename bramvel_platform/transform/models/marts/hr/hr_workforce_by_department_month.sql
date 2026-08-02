{{ config(materialized='table') }}

-- Grain: one row per department, per calendar month, every month that has a
-- snapshot in fact_employee_snapshot (2021-01 to 2025-12).
--
-- Headcount is semi-additive (docs/domains/human-resources.md) -- this mart
-- never sums it across months, it reports one count per month. Full-Time
-- Equivalent is NOT included: bramvel_platform/semantic/registry/hr.yaml
-- marks full_time_equivalent status: blocked -- fact_employee_snapshot has
-- no fte_ratio column, only employment_type (full_time / part_time /
-- seasonal), and turning that into a ratio (e.g. part_time = 0.5) would mean
-- inventing a business figure not in docs/business/parameters.md. This model
-- instead exposes the three employment_type headcounts as-is, which is real
-- data.
--
-- seasonal_headcount is what makes "December headcount is structurally
-- inflated" (docs/domains/human-resources.md) visible and explained rather
-- than just asserted -- see source_systems/entities/employee.py: seasonal
-- store-operations contracts are hired every November and end every
-- January.
--
-- total_labour_cost_eur: base_salary_eur is stored as an annual figure on
-- fact_employee_snapshot (dim_employee.sql's own header note); divided by 12
-- per monthly snapshot row, same convention as
-- bramvel_platform/semantic/registry/hr.yaml's labour_cost_ratio_pct.

with snapshot as (
    select
        f.department_key,
        f.date_key,
        f.employee_key,
        f.employment_type,
        f.base_salary_eur
    from {{ ref('fact_employee_snapshot') }} as f
    where f.employee_key > 0
),

dates as (
    select distinct date_key, year, month, make_date(year, month, 1) as month_start
    from {{ ref('dim_date') }}
    where day = 1
),

dept as (
    select department_key, department_group, department_name, country_code
    from {{ ref('dim_department') }}
    where department_key > 0 and is_current
)

select
    d.department_key,
    d.department_group,
    d.department_name,
    d.country_code,
    dt.year,
    dt.month,
    dt.month_start,
    count(distinct s.employee_key) as headcount,
    count(distinct s.employee_key) filter (where s.employment_type = 'full_time')
        as full_time_headcount,
    count(distinct s.employee_key) filter (where s.employment_type = 'part_time')
        as part_time_headcount,
    count(distinct s.employee_key) filter (where s.employment_type = 'seasonal')
        as seasonal_headcount,
    round(avg(s.base_salary_eur), 2) as avg_base_salary_eur,
    round(sum(s.base_salary_eur) / 12, 2) as total_labour_cost_eur,
    current_timestamp as loaded_at
from dept as d
inner join snapshot as s on d.department_key = s.department_key
inner join dates as dt on s.date_key = dt.date_key
group by 1, 2, 3, 4, 5, 6, 7
