"""Promotional lift: incremental units per promotional line vs. a
non-promotional line, by category.

There is no promotion calendar in this warehouse to measure effectiveness
against: `is_promotional` is an i.i.d. 14% draw per sales line
(`bramvel_platform/source_systems/entities/sales_transaction.py`'s
`_PROMOTIONAL_LINE_RATE`), with no start/end date, mechanic or funding --
`fact_promotion_coverage` builds with its declared grain and zero rows for
the same reason (`docs/catalogs/conformed-dimensions.md`). A promotional
line does get a real, measurable effect though: the generator multiplies
its quantity by `_PROMO_UPLIFT_BY_CATEGORY` (1.4x-3.2x, evenly spaced
across `parameters.CATEGORIES`' fixed order) before computing any amount
from it. That is exactly what this module measures -- a direct,
line-level mean comparison, not a time-series regression -- and it is
checked against that documented generator constant as a calibration
sanity check (same practice EATP-019's own CV estimate followed).
"""

from __future__ import annotations

import numpy as np
import polars as pl
from scipy import stats

from bramvel_platform.lib import parameters

CONFIDENCE_LEVEL = 0.95

_LINE_LEVEL_QUERY = """
    select
        p.category,
        f.promotion_key = -1 as is_promotional,
        f.sold_quantity,
        f.discount_amount_eur,
        f.net_sales_amount_eur,
        f.cost_amount_eur,
        f.gross_sales_amount_eur
    from core.fact_sales_line f
    inner join core.dim_product p on f.product_key = p.product_key
    where p.category is not null
"""


def fetch_line_level(con) -> pl.DataFrame:
    from ..elasticity.panel import decimals_to_float

    return decimals_to_float(con.execute(_LINE_LEVEL_QUERY).pl())


def generator_documented_uplift() -> dict[str, float]:
    """The generator's own `_PROMO_UPLIFT_BY_CATEGORY` constant, evenly
    spaced 1.4x-3.2x across `parameters.CATEGORIES`' fixed order -- used
    only as a calibration reference, never as an assumed input."""
    values = np.linspace(1.4, 3.2, len(parameters.CATEGORIES))
    return dict(zip(parameters.CATEGORIES, values, strict=True))


def estimate_promotional_lift(line_level: pl.DataFrame) -> pl.DataFrame:
    """Welch's t-test (unequal variance) for the mean quantity difference
    between promotional and non-promotional lines, per category. Also
    reports the implied uplift ratio (promo mean / non-promo mean) against
    the generator's own documented constant."""
    documented = generator_documented_uplift()
    rows = []
    for category in sorted(line_level["category"].unique().to_list()):
        sub = line_level.filter(pl.col("category") == category)
        promo = sub.filter(pl.col("is_promotional"))["sold_quantity"].cast(pl.Float64).to_numpy()
        nonpromo = (
            sub.filter(~pl.col("is_promotional"))["sold_quantity"].cast(pl.Float64).to_numpy()
        )

        mean_promo, mean_nonpromo = promo.mean(), nonpromo.mean()
        diff = mean_promo - mean_nonpromo
        t_result = stats.ttest_ind(promo, nonpromo, equal_var=False)
        se = np.sqrt(promo.var(ddof=1) / len(promo) + nonpromo.var(ddof=1) / len(nonpromo))
        z = stats.norm.ppf(1 - (1 - CONFIDENCE_LEVEL) / 2)

        rows.append(
            {
                "category": category,
                "n_promo_lines": len(promo),
                "n_nonpromo_lines": len(nonpromo),
                "mean_qty_promo": mean_promo,
                "mean_qty_nonpromo": mean_nonpromo,
                "incremental_units_per_promo_line": diff,
                "ci_low": diff - z * se,
                "ci_high": diff + z * se,
                "p_value": float(t_result.pvalue),
                "estimated_uplift_ratio": mean_promo / mean_nonpromo,
                "documented_uplift_ratio": documented[category],
            }
        )
    return pl.DataFrame(rows)
