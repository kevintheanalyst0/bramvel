{{ config(materialized='table') }}

-- Grain: one row per department, per calendar month, for every month that
-- has a prior month's snapshot to compare against (2021-02 to 2025-12 --
-- 2021-01 is excluded, there is no 2020-12 snapshot to detect a leaver
-- against).
--
-- Leaver detection: an employee_key present in month M-1's snapshot but
-- absent from month M's is a leaver, attributed to month M -- the same
-- snapshot-presence method
-- bramvel_platform/semantic/engine/computed.py::turnover_rate_pct uses,
-- applied here per month instead of per arbitrary period. Turnover Rate % is
-- always annualised (docs/catalogs/kpi-catalog.md), so
-- turnover_rate_pct_annualised = monthly leavers / average of (headcount at
-- M-1, headcount at M) * 12 -- period_label makes the annualisation explicit
-- on every row rather than leaving it implicit.
--
-- Voluntary Turnover % (docs/catalogs/kpi-catalog.md) is NOT computed here:
-- bramvel_platform/semantic/registry/hr.yaml marks voluntary_turnover_pct
-- status: blocked, because the source has no separation-reason field at
-- all -- fact_employee_snapshot cannot say why someone left. What the
-- source DOES carry is employment_type, so this model splits leavers into
-- seasonal_contract_end_leavers (employment_type = 'seasonal' -- an expected,
-- planned contract end, not attrition) and other_leavers_count (every other
-- exit). This is real, observable data -- it is deliberately not labelled
-- "voluntary" vs "involuntary", which the source cannot support.
--
-- No transfers are simulated (docs/catalogs/conformed-dimensions.md: "the
-- generated source ... simulates turnover, not in-tenure transfers -- every
-- employee has exactly one version"), so an employee's department_key is
-- constant for their whole tenure and a leaver's department is unambiguous.

with snapshot_months as (
    select distinct date_key from {{ ref('fact_employee_snapshot') }}
    where employee_key > 0
),

month_seq as (
    select
        date_key,
        lag(date_key) over (order by date_key) as prior_date_key
    from snapshot_months
),

dates as (
    select distinct date_key, year, month, make_date(year, month, 1) as month_start
    from {{ ref('dim_date') }}
    where day = 1
),

employees as (
    select department_key, date_key, employee_key, employment_type
    from {{ ref('fact_employee_snapshot') }}
    where employee_key > 0
),

headcount_by_month as (
    select department_key, date_key, count(distinct employee_key) as headcount
    from employees
    group by 1, 2
),

leavers as (
    select
        p.department_key,
        ms.date_key,
        count(*) as leavers_count,
        count(*) filter (where p.employment_type = 'seasonal')
            as seasonal_contract_end_leavers_count,
        count(*) filter (where p.employment_type <> 'seasonal') as other_leavers_count
    from month_seq as ms
    inner join employees as p on p.date_key = ms.prior_date_key
    left join employees as c on c.employee_key = p.employee_key and c.date_key = ms.date_key
    where ms.prior_date_key is not null and c.employee_key is null
    group by 1, 2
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
    coalesce(hc_prior.headcount, 0) as headcount_prior_month,
    coalesce(hc.headcount, 0) as headcount_current_month,
    round((coalesce(hc_prior.headcount, 0) + coalesce(hc.headcount, 0)) / 2.0, 1)
        as average_headcount,
    coalesce(l.leavers_count, 0) as leavers_count,
    coalesce(l.seasonal_contract_end_leavers_count, 0) as seasonal_contract_end_leavers_count,
    coalesce(l.other_leavers_count, 0) as other_leavers_count,
    round(
        coalesce(l.leavers_count, 0)
        / nullif((coalesce(hc_prior.headcount, 0) + coalesce(hc.headcount, 0)) / 2.0, 0)
        * 12,
        4
    ) as turnover_rate_pct_annualised,
    'Monthly leavers, annualised x12' as period_label,
    current_timestamp as loaded_at
from dept as d
inner join month_seq as ms on ms.prior_date_key is not null
inner join dates as dt on dt.date_key = ms.date_key
left join headcount_by_month as hc on hc.department_key = d.department_key and hc.date_key = ms.date_key
left join headcount_by_month as hc_prior
    on hc_prior.department_key = d.department_key and hc_prior.date_key = ms.prior_date_key
left join leavers as l on l.department_key = d.department_key and l.date_key = ms.date_key
