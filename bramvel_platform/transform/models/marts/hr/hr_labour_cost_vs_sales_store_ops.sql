{{ config(materialized='table') }}

-- Grain: one row per country, per calendar month. Scoped to store
-- operations only, per the charter ("Labour cost ratio against sales for
-- store operations" -- roadmap/charters/EATP-013.md), a narrower scope than
-- docs/catalogs/kpi-catalog.md's general Labour Cost Ratio % formula (Total
-- labour cost / Net Sales), which would need company-wide labour cost
-- (corporate + DC + regional warehouse + store ops) against company-wide
-- net sales including e-commerce. This model does not compute that broader
-- figure.
--
-- labour_cost_eur: department_group = 'store_operations' only, base_salary_eur
-- (annual) / 12, same convention as hr_workforce_by_department_month.sql.
-- Attributed by country via dim_department.country_code -- store operations
-- departments carry a real store_key of -1 (Unknown), not an individual
-- store (fact_employee_snapshot.sql: "departments are grouped by country
-- and format ... the source cannot say which specific store"), so country
-- is the finest attribution available.
--
-- net_sales_eur: fact_sales_line WHERE store_key <> -2 -- physical store
-- channel only (store_key = -2 marks pure e-commerce,
-- docs/catalogs/conformed-dimensions.md), matching "store operations" scope
-- on both sides of the ratio.
--
-- Scale correction: fact_employee_snapshot is generated at full, unscaled
-- cardinality regardless of profile (docs/catalogs/conformed-dimensions.md:
-- "31,400 rows per month is small"), so labour_cost_eur is a real,
-- full-scale figure even when the warehouse was built at `dev` scale (factor
-- 0.001). fact_sales_line, in contrast, IS scaled down by that factor
-- (docs/business/parameters.md's scaling rule) -- at `dev` scale a Spain
-- store month shows ~EUR 225K instead of the true ~EUR 225M. Dividing
-- net sales by the same documented scale_factor projects it back to the
-- workforce's full scale before dividing -- not an invented number, the
-- documented conversion factor for the profile the warehouse was built at
-- (dbt_project.yml's `scale_factor` var). Without this correction the ratio
-- would be off by 1/scale_factor (~1000x at dev) and read as a nonsensical
-- >1000%.

with labour_cost as (
    select
        d.country_code,
        dt.year,
        dt.month,
        sum(f.base_salary_eur) / 12 as labour_cost_eur
    from {{ ref('fact_employee_snapshot') }} as f
    inner join {{ ref('dim_department') }} as d
        on f.department_key = d.department_key
        and d.department_group = 'store_operations'
        and d.is_current
    inner join {{ ref('dim_date') }} as dt on f.date_key = dt.date_key and dt.day = 1
    where f.employee_key > 0
    group by 1, 2, 3
),

store_sales as (
    select
        s.country_code,
        dt.year,
        dt.month,
        sum(f.net_sales_amount_eur) as net_sales_eur
    from {{ ref('fact_sales_line') }} as f
    inner join {{ ref('dim_store') }} as s on f.store_key = s.store_key
    inner join {{ ref('dim_date') }} as dt on f.date_key = dt.date_key
    where f.store_key <> -2
    group by 1, 2, 3
)

select
    coalesce(lc.country_code, ss.country_code) as country_code,
    coalesce(lc.year, ss.year) as year,
    coalesce(lc.month, ss.month) as month,
    coalesce(lc.labour_cost_eur, 0) as labour_cost_eur,
    coalesce(ss.net_sales_eur, 0) as net_sales_eur_measured,
    round(coalesce(ss.net_sales_eur, 0) / {{ var("scale_factor") }}, 2)
        as net_sales_eur_scale_corrected,
    {{ var("scale_factor") }} as scale_factor_applied,
    round(
        coalesce(lc.labour_cost_eur, 0)
        / nullif(coalesce(ss.net_sales_eur, 0) / {{ var("scale_factor") }}, 0),
        4
    ) as labour_cost_ratio_pct,
    current_timestamp as loaded_at
from labour_cost as lc
full outer join store_sales as ss
    on lc.country_code = ss.country_code and lc.year = ss.year and lc.month = ss.month
