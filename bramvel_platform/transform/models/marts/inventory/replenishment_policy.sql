{{ config(materialized='table') }}

-- Grain: one row per SKU, store. EATP-019 Inventory Optimization. Output of
-- projects/EATP-019/src/build_policy.py -- a formula applied to EATP-017's
-- forecast and this project's own measured protection interval, not a SQL
-- aggregation of `core` -- same precedent as this mart's sibling
-- demand_sku_location_week.sql (EATP-017): a Python pipeline output, read
-- via read_parquet, path repo-root-relative (every documented `dbt build`
-- in this repository runs from the repo root).
--
-- Narrowed from the charter's generic "SKU-location" to SKU-store only,
-- and Fresh Food is excluded entirely -- both documented at length in
-- projects/EATP-019/src/policy/eligibility.py's module docstring and
-- projects/EATP-019/README.md's "Scope" section: no store-to-warehouse
-- network topology exists to route a distribution centre's own
-- replenishment demand, and EATP-017's own forecast (this mart's
-- mandatory upstream input) never covers one; Fresh Food has no shelf-life
-- parameter in docs/business/parameters.md to model its perishability.
--
-- reorder_point_units and the order-up-to level are the same number under
-- this project's periodic-review policy -- see src/policy/formula.py's
-- module docstring for why only one column is carried.

select
    product_key,
    product_id,
    category,
    store_key,
    store_id,
    store_format,
    country_code,
    abc_class,
    service_level_target,
    service_level_z,
    weekly_demand_mean_units,
    weekly_demand_std_units,
    protection_interval_weeks_mean,
    protection_interval_weeks_std,
    lead_time_source,
    on_hand_quantity,
    standard_cost_eur,
    safety_stock_units,
    reorder_point_units,
    order_quantity_units,
    safety_stock_value_eur,
    reorder_point_value_eur,
    on_hand_value_eur_derived as on_hand_value_eur,
    generated_at
from read_parquet('projects/EATP-019/outputs/replenishment_policy.parquet')
