{{ config(materialized='table') }}

-- Grain: one row per (hire month, employment type, months since hire).
--
-- hire_month is dim_employee.valid_from, truncated to month -- the same
-- proxy bramvel_platform/semantic/registry/hr.yaml's average_tenure metric
-- uses ("dim_employee has no explicit hire_date; valid_from is used as a
-- proxy ... every employee has exactly one Type 2 version").
--
-- Cohorts start at 2021-02, not 2021-01: the 2021-01 snapshot is the entire
-- initial workforce (docs/business/parameters.md: 31,400 employees), almost
-- all of whom were hired well before history starts -- their valid_from is
-- clamped to 2021-01-01 by dim_employee.sql's bootstrap, the same
-- left-censoring customer_cohort_retention.sql documents for pre-2021
-- customers. Including 2021-01 as a "hire cohort" would treat the whole
-- pre-existing workforce as new hires and collapse survival to a
-- meaningless ~100%-then-cliff curve. From 2021-02 onward, valid_from is a
-- real observed hire event (someone who was not in the prior month's
-- snapshot and is in this one).
--
-- employment_type is included in the grain (not just hire month) so a
-- seasonal cohort's survival can be isolated cleanly: November also hires
-- ordinary full_time/part_time replacements for that month's regular
-- turnover, alongside the seasonal intake -- grouping by hire month alone
-- would mix the two and understate how close to 0% seasonal survival drops
-- after their January contract end. employment_type = 'seasonal' (an
-- expected, planned contract end, see
-- hr_turnover_by_department_month.sql) shows a real, expected cliff at
-- month 2 -- not filtered out, since it is genuine signal, not a data
-- quality issue.

with real_employees as (
    select employee_id, date_trunc('month', valid_from) as hire_month, employment_type
    from {{ ref('dim_employee') }}
    where employee_key > 0
        and valid_from > cast('{{ var("history_start") }}' as date)
),

activity as (
    select distinct
        e.employee_id,
        date_trunc('month', d.calendar_date) as activity_month
    from {{ ref('fact_employee_snapshot') }} as f
    inner join {{ ref('dim_employee') }} as e on f.employee_key = e.employee_key
    inner join {{ ref('dim_date') }} as d on f.date_key = d.date_key
    where f.employee_key > 0
),

calendar_months as (
    select distinct date_trunc('month', calendar_date) as activity_month
    from {{ ref('dim_date') }}
    where calendar_date between cast('{{ var("history_start") }}' as date)
        and cast('{{ var("history_end") }}' as date)
),

cohort_months as (
    select
        re.employee_id,
        re.hire_month,
        re.employment_type,
        cm.activity_month,
        date_diff('month', re.hire_month, cm.activity_month) as months_since_hire
    from real_employees as re
    inner join calendar_months as cm on cm.activity_month >= re.hire_month
)

select
    cm.hire_month,
    cm.employment_type,
    cm.months_since_hire,
    count(distinct cm.employee_id) as cohort_size,
    count(distinct a.employee_id) as active_employees,
    count(distinct a.employee_id) / nullif(count(distinct cm.employee_id), 0) as survival_pct,
    current_timestamp as loaded_at
from cohort_months as cm
left join activity as a on cm.employee_id = a.employee_id and cm.activity_month = a.activity_month
group by 1, 2, 3
