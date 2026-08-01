"""Opening inventory position — one row per (product, location) ranged at the
start of the data history (2021-01-01).

A one-time seed for the recurring inventory_movement/inventory_snapshot
stages, not a recurring entity itself — a single file, like the stage-1
static entities.

Grain is (product, location), and both dimensions keep full cardinality at
every scale profile (docs/business/parameters.md scaling rule): the
resulting row count is bounded by SKU count x location count x assortment
fraction, none of which are scaled quantities. This does not reconcile
neatly with the "Expected row counts at dev" table's entry for
fact_inventory_snapshot, which looks like it assumes the same 0.001 factor
applied to sales/purchase facts — but that table is explicitly described as
approximate disk-size guidance, while "all other dimensions keep full
cardinality" is stated as a hard rule with no hedging. This generator
follows the rule: assortment stays realistic at every profile, and the
resulting row count is whatever that produces, not a forced match to the
dev-scale disk-size estimate.

docs/domains/inventory.md: "Fresh categories are cross-docked and hold no
snapshot position at distribution centres" — applied here to both
distribution centres and regional warehouses, since both cross-dock
perishables onward rather than storing them.

Assortment fractions and on-hand quantity ranges per location type have no
documented figure behind them and are implementation choices. Standard cost
derives from the product's own selling price and the documented 24.8% gross
margin, matching the same derivation used in purchase_order.py.

**On-hand quantity is scaled by `profile_factor`** (floored at 1 unit per
row) -- unlike the assortment fraction / row count above, this is a
*measure*, not a cardinality, and every other fact in this generator scales
its total volume the same way: purchase_order.py scales order *count* by
`profile_factor` while its per-line `_ORDER_QUANTITY_RANGE` stays a fixed
realistic range, and sales_transaction.py does the equivalent for sales
volume. Before this fix, on_hand_quantity used that same fixed realistic
range *unscaled*, at full cardinality, so opening stock came out
~1,000x larger than the profile-scaled demand it was supposed to face --
found and fixed while investigating EATP-009's Stockout Rate / Inventory
Turnover acceptance criteria (docs/model.md has the full account). Flooring
at 1 unit (not 0) means the row-count floor still dominates the aggregate
total at `dev`'s 0.001 factor -- full assortment cardinality alone puts a
lower bound on total starting stock no per-row quantity scaling can get
under. Documented, not hidden, in EATP-009's README.
"""

import numpy as np
import polars as pl

from bramvel_platform.lib import parameters

_FRESH_FOOD_CATEGORY = "Fresh Food"

# (assortment_fraction, on_hand_quantity_range) -- quantity range is at full
# (profile_factor = 1.0) scale; generate() scales it down per profile.
_STORE_FORMAT_PROFILE = {
    "hyper": (0.75, (20, 400)),
    "market": (0.50, (10, 200)),
    "express": (0.28, (5, 100)),
}
_WAREHOUSE_TYPE_PROFILE = {
    "distribution_centre": (0.90, (200, 5_000)),
    "regional_warehouse": (0.85, (150, 3_000)),
}


def _scale_qty_range(qty_range: tuple[int, int], profile_factor: float) -> tuple[int, int]:
    low = max(1, round(qty_range[0] * profile_factor))
    high = max(low + 1, round(qty_range[1] * profile_factor))
    return low, high


def generate(
    rng: np.random.Generator,
    profile_factor: float,
    store_df: pl.DataFrame,
    warehouse_df: pl.DataFrame,
    product_df: pl.DataFrame,
) -> pl.DataFrame:
    all_ids = product_df["product_id"].to_numpy()
    all_costs = (product_df["base_price_eur"] * (1 - parameters.GROSS_MARGIN)).round(2).to_numpy()

    is_fresh = (product_df["category"] == _FRESH_FOOD_CATEGORY).to_numpy()
    non_fresh_ids = all_ids[~is_fresh]
    non_fresh_costs = all_costs[~is_fresh]

    frames = []

    for row in warehouse_df.iter_rows(named=True):
        fraction, qty_range = _WAREHOUSE_TYPE_PROFILE[row["warehouse_type"]]
        qty_range = _scale_qty_range(qty_range, profile_factor)
        n = round(len(non_fresh_ids) * fraction)
        chosen = rng.choice(len(non_fresh_ids), size=n, replace=False)
        frames.append(
            pl.DataFrame(
                {
                    "product_id": non_fresh_ids[chosen],
                    "location_id": [row["warehouse_id"]] * n,
                    "location_type": ["warehouse"] * n,
                    "location_subtype": [row["warehouse_type"]] * n,
                    "standard_cost_eur": non_fresh_costs[chosen],
                    "on_hand_quantity": rng.integers(*qty_range, size=n),
                }
            )
        )

    for row in store_df.iter_rows(named=True):
        fraction, qty_range = _STORE_FORMAT_PROFILE[row["store_format"]]
        qty_range = _scale_qty_range(qty_range, profile_factor)
        n = round(len(all_ids) * fraction)
        chosen = rng.choice(len(all_ids), size=n, replace=False)
        frames.append(
            pl.DataFrame(
                {
                    "product_id": all_ids[chosen],
                    "location_id": [row["store_id"]] * n,
                    "location_type": ["store"] * n,
                    "location_subtype": [row["store_format"]] * n,
                    "standard_cost_eur": all_costs[chosen],
                    "on_hand_quantity": rng.integers(*qty_range, size=n),
                }
            )
        )

    return pl.concat(frames).with_columns(pl.lit(parameters.HISTORY_START).alias("position_date"))
