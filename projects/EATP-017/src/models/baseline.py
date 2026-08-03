"""Naive carry-forward baseline.

EATP-016's seasonal-naive (lag-52) baseline assumed a series has 52 weeks
of continuous history to look back on. At this project's grain, that
assumption fails for the vast majority of series: 3,469,985 of the
3,469,985+771,894 = 4,241,879 panel rows (~82%) are the *first-ever*
observation for their (product, store) pair (see README.md), so a lag-52
baseline would be null almost everywhere. The appropriate naive baseline
for this intermittent-demand grain is carry-forward: the last observed
value, falling back to the (category, store_format) trailing median for a
series with no prior observation at all -- the same fallback tier
`features/panel.add_censoring_correction` already computes.
"""

from __future__ import annotations

import polars as pl


def add_naive_forecast(panel: pl.DataFrame) -> pl.DataFrame:
    """`naive_forecast` = lag_1 (last observed corrected demand), falling
    back to the trailing (category, store_format) median for a series with
    no prior observation of its own yet -- the same cold-start fallback
    `features/panel.add_censoring_correction` computes.
    """
    return panel.with_columns(
        pl.coalesce(pl.col("lag_1"), pl.col("category_store_trailing_median_demand")).alias(
            "naive_forecast"
        )
    )
