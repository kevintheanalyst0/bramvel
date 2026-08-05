"""Eligible SKU-store universe for the replenishment policy.

Grain: one row per (product_key, store_key) that has both an active
horizon-1 demand forecast (EATP-017's mart_forecast.demand_sku_location_week)
and a current inventory position (EATP-009's mart_inventory.inventory_
weekly_position_by_sku_location at its latest snapshot). The forecast mart
is already scoped to real stores only and to SKU-store pairs active in the
most recent forecasted week -- EATP-017's own README documents why (demand
only happens at a real store; a warehouse never sells). This project
narrows the charter's generic "SKU-location" grain to SKU-store for the
same reason: no store-to-warehouse network topology exists in the
conformed dimensions to route a distribution centre's own replenishment
demand, and EATP-017 -- this project's mandatory upstream input -- never
forecasts one. See README.md "Scope" for the full reasoning.

Fresh Food is excluded here (docs/domains/inventory.md: cross-docked, no
warehouse-held position) -- see README.md "Fresh Food exclusion" for why
it is also excluded at store grain, where it *does* carry a position: no
shelf-life parameter exists in docs/business/parameters.md to model its
perishability, and hard rule 5 forbids inventing one.
"""

from __future__ import annotations

import polars as pl

FRESH_CATEGORY = "Fresh Food"
FORECAST_HORIZON_WEEKS = 1

_ELIGIBILITY_QUERY = """
    with latest_snapshot as (
        select max(date_key) as date_key
        from mart_inventory.inventory_weekly_position_by_sku_location
    )
    select
        f.product_key,
        p.product_id,
        p.product_name,
        p.category,
        f.store_key,
        s.store_id,
        s.store_format,
        s.country_code,
        f.forecast_demand_units,
        f.forecast_lower_units,
        f.forecast_upper_units,
        pos.on_hand_quantity,
        pos.on_hand_value_eur,
        abc.abc_class
    from mart_forecast.demand_sku_location_week f
    inner join core.dim_product p on f.product_key = p.product_key
    inner join core.dim_store s on f.store_key = s.store_key and s.is_current
    inner join mart_inventory.inventory_weekly_position_by_sku_location pos
        on f.product_key = pos.product_key
        and f.store_key = pos.store_key
        and pos.date_key = (select date_key from latest_snapshot)
    inner join mart_inventory.inventory_abc_classification_by_sku abc
        on f.product_key = abc.product_key
    where f.horizon_weeks = ?
        and p.category <> ?
"""


def fetch_eligible_universe(con) -> pl.DataFrame:
    return con.execute(_ELIGIBILITY_QUERY, [FORECAST_HORIZON_WEEKS, FRESH_CATEGORY]).pl()
