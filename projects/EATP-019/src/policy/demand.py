"""Weekly demand mean/std per SKU-store, derived from EATP-017's own
calibrated prediction interval (mart_forecast.demand_sku_location_week),
never re-estimated independently -- this project's objective is to
*convert* EATP-017's predictions into policy, not to re-model demand.

EATP-017's own acceptance criterion (roadmap/charters/EATP-017.md) requires
"roughly 80% of actuals fall inside the 80% interval" and its README
reports that calibration holds. An 80% central interval of a normal
distribution spans the 10th to 90th percentile, so the implied standard
deviation is (upper - lower) / (2 * z_0.90).
"""

from __future__ import annotations

import polars as pl
from scipy.stats import norm

Z_80_HALF_WIDTH = norm.ppf(0.90)  # ~1.2816


def add_weekly_demand_stats(df: pl.DataFrame) -> pl.DataFrame:
    return df.with_columns(
        pl.col("forecast_demand_units").alias("weekly_demand_mean_units"),
        (
            (pl.col("forecast_upper_units") - pl.col("forecast_lower_units"))
            / (2 * Z_80_HALF_WIDTH)
        ).alias("weekly_demand_std_units"),
    )
