"""Cannibalisation between substitute products.

`docs/catalogs/conformed-dimensions.md` has no finer product grouping than
`dim_product.subcategory_id` (340 subcategories, ~200 products each at
`dev` scale) -- there is no dedicated "substitute group" entity, and
adding one would need an ADR per `docs/catalogs/conformed-dimensions.md`'s
own rule. Each pair here is the top-2-by-revenue products within one
subcategory: the finest available proxy for "closest substitute", not a
verified one -- documented as a limitation in the README, same treatment
EATP-019 gave its own ABC service-level assumption.

For each pair (A, B), one regression on B's monthly panel:

    log(qty_B) ~ month_index + December + August + promo_share_B + promo_share_A

`promo_share_A`'s coefficient is the cross effect: negative and
significant would mean B's demand falls when A is heavily promoted
(substitution/cannibalisation); positive would mean a halo effect;
statistically indistinguishable from zero is the expected, honest result
given the generator assigns `is_promotional` independently per line, per
product (`_PROMOTIONAL_LINE_RATE`) with no cross-product mechanism at all
(`bramvel_platform/source_systems/entities/sales_transaction.py`).
`promo_share_B` is included so B's own promotional uplift is never
misattributed to A.
"""

from __future__ import annotations

import numpy as np
import polars as pl
import statsmodels.api as sm

CONFIDENCE_LEVEL = 0.95
MIN_OVERLAP_MONTHS = 12

_SUBSTITUTE_PAIR_CANDIDATES_QUERY = """
    with base as (
        select
            p.category,
            p.subcategory_id,
            p.product_key,
            p.product_id,
            p.product_name,
            sum(f.net_sales_amount_eur) as net_sales_amount_eur,
            count(distinct date_trunc('month', d.calendar_date)) as n_months
        from core.fact_sales_line f
        inner join core.dim_date d on f.date_key = d.date_key
        inner join core.dim_product p on f.product_key = p.product_key
        where p.category is not null
        group by 1, 2, 3, 4, 5
    ),
    ranked as (
        select *, row_number() over (partition by subcategory_id order by net_sales_amount_eur desc) as rn
        from base
        where n_months >= ?
    )
    select category, subcategory_id, product_key, product_id, product_name, net_sales_amount_eur, rn
    from ranked
    where rn <= 2
    qualify count(*) over (partition by subcategory_id) = 2
    order by subcategory_id, rn
"""


def fetch_substitute_pair_candidates(con, min_months: int = MIN_OVERLAP_MONTHS) -> pl.DataFrame:
    """Subcategories with exactly two qualifying products (>= min_months of
    history each) -- each such subcategory yields one substitute pair."""
    return con.execute(_SUBSTITUTE_PAIR_CANDIDATES_QUERY, [min_months]).pl()


def select_pairs(candidates: pl.DataFrame, n_pairs: int) -> pl.DataFrame:
    """Deterministic selection: the n_pairs subcategories with the most
    combined revenue (best-populated panels, tightest estimates)."""
    totals = (
        candidates.group_by("subcategory_id")
        .agg(pl.col("net_sales_amount_eur").sum().alias("pair_net_sales_amount_eur"))
        .sort("pair_net_sales_amount_eur", descending=True)
        .head(n_pairs)
    )
    return candidates.join(totals, on="subcategory_id").sort(
        "pair_net_sales_amount_eur", "rn", descending=[True, False]
    )


def _to_float(series: pl.Series) -> np.ndarray:
    return series.cast(pl.Float64).to_numpy()


def estimate_cross_effect(panel_a: pl.DataFrame, panel_b: pl.DataFrame) -> dict:
    """Fit the cross-effect regression for one (A, B) pair. `panel_a` and
    `panel_b` are each `add_sku_month_features`-shaped (one row per
    product_key/month)."""
    # Joined on (year, month), not `month_start_date` -- that column is
    # `MIN(calendar_date)` *of the first sale that month*, which can land
    # on a different day of the month for A than for B and would silently
    # fail to match almost every month.
    joined = panel_b.join(
        panel_a.select("year", "month", pl.col("promo_share").alias("promo_share_a")),
        on=["year", "month"],
        how="inner",
    )
    if joined.height < MIN_OVERLAP_MONTHS:
        return {"n_overlap_months": joined.height, "usable": False}

    y = np.log(_to_float(joined["sold_quantity"]))
    x_cols = ["month_index", "is_december", "is_august", "promo_share", "promo_share_a"]
    x = sm.add_constant(np.column_stack([_to_float(joined[c]) for c in x_cols]))
    result = sm.OLS(y, x).fit(cov_type="HC1")

    cross_idx = x_cols.index("promo_share_a") + 1  # +1 for the constant column
    ci_low, ci_high = result.conf_int(alpha=1 - CONFIDENCE_LEVEL)[cross_idx]
    return {
        "n_overlap_months": joined.height,
        "usable": True,
        "cross_effect_coef": float(result.params[cross_idx]),
        "ci_low": float(ci_low),
        "ci_high": float(ci_high),
        "p_value": float(result.pvalues[cross_idx]),
        "r_squared": float(result.rsquared),
    }
