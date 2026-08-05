"""King's formula for safety stock under joint demand and protection-
interval uncertainty, and the resulting order-up-to level / order
quantity.

    SS = Z * sqrt(L * sigma_d^2 + d^2 * sigma_L^2)

d, sigma_d: weekly demand mean/std (demand.py). L, sigma_L: protection
interval mean/std, in weeks (lead_time.py) -- this is the standard formula
for a periodic-review system where both demand *and* the length of the
review-plus-lead interval are random (Silver, Pyke & Peterson, Inventory
Management and Production Planning and Scheduling), which fits this
project: lead_time.py measures the protection interval empirically rather
than assuming a fixed one, so its variance is real and must be carried
through, not dropped as King's simpler fixed-lead-time special case would.

Because replenishment is periodic (weekly review, per docs/domains/
inventory.md), not continuous-review, the reorder point and the
order-up-to level coincide: both equal the stock needed to cover expected
demand over one protection interval plus the safety buffer. This module
exposes both names (`reorder_point_units` and, in build_policy.py's
output, the same value) since the charter asks for "reorder point and
order quantity", but they are the same number under this review policy --
documented here rather than silently duplicated.

No EOQ / economic order quantity is computed: that formula needs a fixed
ordering cost and a holding cost rate, and neither exists in
docs/business/parameters.md (hard rule 5 forbids inventing one). Order
quantity is instead the data-only top-up a periodic system uses: however
much closes the gap between the order-up-to level and current on-hand.
"""

from __future__ import annotations

import polars as pl


def add_policy(df: pl.DataFrame) -> pl.DataFrame:
    d = pl.col("weekly_demand_mean_units")
    sigma_d = pl.col("weekly_demand_std_units")
    ell = pl.col("protection_interval_weeks_mean")
    sigma_l = pl.col("protection_interval_weeks_std")
    z = pl.col("service_level_z")

    safety_stock = z * (ell * sigma_d.pow(2) + d.pow(2) * sigma_l.pow(2)).sqrt()
    order_up_to = d * ell + safety_stock

    df = df.with_columns(
        safety_stock.alias("safety_stock_units"),
        order_up_to.alias("reorder_point_units"),
    )
    return df.with_columns(
        (pl.col("reorder_point_units") - pl.col("on_hand_quantity"))
        .clip(lower_bound=0)
        .alias("order_quantity_units")
    )
