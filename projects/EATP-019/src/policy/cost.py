"""Standard cost per SKU, for valuing the safety stock and reorder point
this project computes in units.

docs/domains/inventory.md: "Inventory is valued at standard cost." No
product-cost dimension is exposed in core/mart_* (docs/architecture/
platform.md: consumption projects read core and mart_* only, never raw or
stg), so this derives it the same way core/facts/fact_inventory_movement.sql
derives movement value: on_hand_value_eur / on_hand_quantity, averaged
across every non-zero snapshot row for the product over the full history
and every location -- network-wide, robust to any single zero-stock
location or week, and computed here from `core` rather than reusing that
model's own `stg` intermediate.
"""

from __future__ import annotations

import polars as pl

_UNIT_COST_QUERY = """
    select
        product_key,
        sum(on_hand_value_eur) / sum(on_hand_quantity) as standard_cost_eur
    from core.fact_inventory_snapshot
    where on_hand_quantity > 0
    group by product_key
"""


def fetch_unit_cost(con) -> pl.DataFrame:
    return con.execute(_UNIT_COST_QUERY).pl()
