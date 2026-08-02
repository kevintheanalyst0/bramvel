{{ config(materialized='table') }}

-- Grain: one row per department, per calendar month, full history
-- (2021-01 to 2025-12). Feeds the P&L waterfall, budget-vs-actual tab
-- (department-month is the finest grain docs/domains/finance.md allows) and
-- the country comparison view.
--
-- "Business unit" (docs/catalogs/glossary.md: Commercial/Operations/Supply
-- Chain/Finance/IT/HR) has no column anywhere in the warehouse -- no source
-- system emits it and it is not in docs/catalogs/conformed-dimensions.md.
-- department_group (Corporate/Distribution centres/Regional warehouses/
-- Store operations, dim_department) is the nearest thing that actually
-- exists at the fact grain, so this model uses it as the operative
-- business-unit segmentation. EATP-011 design decision, not a catalog term.
--
-- Revenue and COGS live on fact_sales_line (store_key), never on
-- fact_gl_entry (its revenue/COGS postings always carry department_key =
-- -2 Not Applicable -- gl_entry.py posts them by store/day, not by
-- department). Store Operations departments are "grouped by country and
-- format, not one per store" (docs/business/parameters.md: 86 departments
-- across 18 country x format pairs, so several departments share each
-- pair -- e.g. 5 separate "Store Operations - ES hyper (n)" departments).
-- department.py assigns no other basis for splitting a pair's stores across
-- its departments, so a store's revenue is split *equally* across every
-- department sharing its (country_code, store_format) -- joining directly
-- would count the same sale once per department sharing the pair (up to 5x
-- here) instead of once. Non-store departments (Corporate, DC, RW) carry no
-- revenue or COGS by construction; this is not a gap, they do not sell
-- anything.
--
-- E-commerce sales (store_key = -2, dim_store.country_code/store_format
-- both null/"Not Applicable" for that special member) match no department
-- by construction -- there is no e-commerce department in dim_department,
-- and inventing one would need an ADR. Their revenue and COGS land on
-- department_key = -2 (Not Applicable), the same special member
-- fact_gl_entry's own revenue postings already use for exactly this
-- "does not belong to a department" case.
--
-- OPEX comes from fact_gl_entry (payroll + the flat opex account, both
-- account_type = 'OPEX' per docs/catalogs/kpi-catalog.md), which posts by
-- department_id and rolls up correctly here. Depreciation is deliberately
-- excluded from this model: it posts by warehouse_id only (gl_entry.py has
-- no per-department fixed-asset model, so every depreciation entry carries
-- department_key = -2 Not Applicable) and EBITDA excludes it by definition
-- anyway (docs/catalogs/kpi-catalog.md: "excludes depreciation and
-- amortisation") -- the charter scopes this mart's P&L "down to EBITDA",
-- so there is no line here that would use it.

with departments as (
    -- Real departments plus the -2 Not Applicable special member (the
    -- e-commerce/unattributed revenue bucket) -- excludes only -1 Unknown.
    select department_key, department_group, department_name, country_code, store_format
    from {{ ref('dim_department') }}
    where is_current and department_key <> -1
),

months as (
    select distinct year, month, make_date(year, month, 1) as month_start
    from {{ ref('dim_date') }}
    where calendar_date between cast('{{ var("history_start") }}' as date)
        and cast('{{ var("history_end") }}' as date)
),

department_months as (
    select d.department_key, d.department_group, d.department_name, m.year, m.month, m.month_start
    from departments as d
    cross join months as m
),

dept_counts_by_pair as (
    select country_code, store_format, count(*) as dept_count
    from departments
    where department_group = 'store_operations'
    group by 1, 2
),

revenue_cogs as (
    -- Divided by dept_count: the join fans a sale out once per department
    -- sharing its (country_code, store_format), so each department's own
    -- SUM already equals the pair's full total -- dividing gives the equal
    -- split. Unmatched rows (e-commerce, or any store whose pair somehow
    -- has no department) fall through to department_key = -2, undivided.
    select
        coalesce(dep.department_key, -2) as department_key,
        dt.year,
        dt.month,
        sum(f.net_sales_amount_eur) / coalesce(dc.dept_count, 1) as revenue_eur,
        sum(f.cost_amount_eur) / coalesce(dc.dept_count, 1) as cogs_eur
    from {{ ref('fact_sales_line') }} as f
    inner join {{ ref('dim_store') }} as s on f.store_key = s.store_key
    inner join {{ ref('dim_date') }} as dt on f.date_key = dt.date_key
    left join {{ ref('dim_department') }} as dep
        on dep.department_group = 'store_operations'
        and dep.country_code = s.country_code
        and dep.store_format = s.store_format
        and dep.is_current
    left join dept_counts_by_pair as dc
        on dc.country_code = s.country_code and dc.store_format = s.store_format
    group by 1, 2, 3, dc.dept_count
),

opex as (
    select
        f.department_key,
        dt.year,
        dt.month,
        sum(f.debit_amount_eur) - sum(f.credit_amount_eur) as opex_eur
    from {{ ref('fact_gl_entry') }} as f
    inner join {{ ref('dim_date') }} as dt on f.date_key = dt.date_key
    where f.account_type = 'OPEX'
    group by 1, 2, 3
)

select
    dm.department_key,
    dm.department_group,
    dm.department_name,
    dm.year,
    dm.month,
    dm.month_start,
    coalesce(rc.revenue_eur, 0) as revenue_eur,
    coalesce(rc.cogs_eur, 0) as cogs_eur,
    coalesce(rc.revenue_eur, 0) - coalesce(rc.cogs_eur, 0) as gross_profit_eur,
    coalesce(o.opex_eur, 0) as opex_eur,
    coalesce(rc.revenue_eur, 0) - coalesce(rc.cogs_eur, 0) - coalesce(o.opex_eur, 0) as ebitda_eur,
    current_timestamp as loaded_at
from department_months as dm
left join revenue_cogs as rc
    on dm.department_key = rc.department_key and dm.year = rc.year and dm.month = rc.month
left join opex as o
    on dm.department_key = o.department_key and dm.year = o.year and dm.month = o.month
