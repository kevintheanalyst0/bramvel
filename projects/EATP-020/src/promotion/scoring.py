"""Underperforming-promotion scoring, per category.

There is no promotion ID in this warehouse to score individually
(`lift.py`'s module docstring) -- "promotions" here means each category's
promotional-line population as a whole. Standard promotional-ROI
decomposition:

    baseline_units      = units that would have sold anyway, at full
                          margin, even with no promotion
                          (n_promo_lines * mean_qty_nonpromo)
    incremental_units    = the extra units the promotion caused
                          (n_promo_lines * incremental_units_per_promo_line,
                          from lift.py)
    margin_given_up      = baseline_units * (unit_margin_normal - unit_margin_promo)
                          -- margin sacrificed by discounting units that
                          would have sold at full price anyway
    margin_gained        = incremental_units * unit_margin_promo
                          -- margin earned on the extra units
    gross_promo_margin   = margin_gained - margin_given_up
    pullforward_cost     = only applied when pullforward.py's post-promo
                          coefficient is statistically significant
                          (p < 0.05); an approximate EUR translation of a
                          small log-linear effect -- see README's Method
                          section for the derivation and its caveats.
    net_promo_margin     = gross_promo_margin - pullforward_cost

A category is flagged underperforming when net_promo_margin_eur < 0.
"""

from __future__ import annotations

import polars as pl

SIGNIFICANCE_LEVEL = 0.05

_CATEGORY_MARGIN_INPUTS_QUERY = """
    select
        p.category,
        avg(f.net_sales_amount_eur / nullif(f.sold_quantity, 0))
            as avg_unit_price_all,
        sum(case when f.promotion_key = -2 then f.gross_sales_amount_eur end)
            / nullif(sum(case when f.promotion_key = -2 then f.sold_quantity end), 0)
            as unit_price_normal,
        sum(case when f.promotion_key = -2 then f.cost_amount_eur end)
            / nullif(sum(case when f.promotion_key = -2 then f.sold_quantity end), 0)
            as unit_cost_normal,
        sum(case when f.promotion_key = -1 then f.net_sales_amount_eur end)
            / nullif(sum(case when f.promotion_key = -1 then f.sold_quantity end), 0)
            as unit_net_price_promo,
        sum(case when f.promotion_key = -1 then f.cost_amount_eur end)
            / nullif(sum(case when f.promotion_key = -1 then f.sold_quantity end), 0)
            as unit_cost_promo,
        sum(f.net_sales_amount_eur) / count(distinct d.iso_year || '-' || d.iso_week)
            as avg_weekly_net_sales_eur
    from core.fact_sales_line f
    inner join core.dim_date d on f.date_key = d.date_key
    inner join core.dim_product p on f.product_key = p.product_key
    where p.category is not null
    group by 1
"""


def fetch_category_margin_inputs(con) -> pl.DataFrame:
    from ..elasticity.panel import decimals_to_float

    return decimals_to_float(con.execute(_CATEGORY_MARGIN_INPUTS_QUERY).pl())


def score_promotions(
    lift: pl.DataFrame,
    pullforward: pl.DataFrame,
    margin_inputs: pl.DataFrame,
) -> pl.DataFrame:
    df = lift.join(margin_inputs, on="category").join(
        pullforward.select("category", "post_promo_coef", "post_promo_p_value"), on="category"
    )
    df = df.with_columns(
        (pl.col("unit_price_normal") - pl.col("unit_cost_normal")).alias("unit_margin_normal"),
        (pl.col("unit_net_price_promo") - pl.col("unit_cost_promo")).alias("unit_margin_promo"),
        (pl.col("n_promo_lines") * pl.col("mean_qty_nonpromo")).alias("baseline_units"),
        (pl.col("n_promo_lines") * pl.col("incremental_units_per_promo_line")).alias(
            "incremental_units"
        ),
    )
    df = df.with_columns(
        (
            pl.col("incremental_units") * pl.col("unit_margin_promo")
            - pl.col("baseline_units")
            * (pl.col("unit_margin_normal") - pl.col("unit_margin_promo"))
        ).alias("gross_promo_margin_eur"),
    )
    # Approximate EUR translation of the (small, log-linear) pull-forward
    # effect: 3 weeks at the category's average weekly net sales, scaled
    # by the coefficient's implied fractional change at the network's
    # average promotional share (~14%). Only applied when significant --
    # otherwise the honest reading is "no detectable pull-forward",
    # not "zero pull-forward, precisely measured".
    mean_promo_share = 0.14
    df = df.with_columns(
        pl.when(pl.col("post_promo_p_value") < SIGNIFICANCE_LEVEL)
        .then(
            -pl.col("post_promo_coef") * mean_promo_share * pl.col("avg_weekly_net_sales_eur") * 3
        )
        .otherwise(0.0)
        .alias("pullforward_cost_eur")
    )
    df = df.with_columns(
        (pl.col("gross_promo_margin_eur") - pl.col("pullforward_cost_eur")).alias(
            "net_promo_margin_eur"
        ),
    )
    df = df.with_columns((pl.col("net_promo_margin_eur") < 0).alias("is_underperforming"))
    return df.select(
        "category",
        "n_promo_lines",
        "incremental_units_per_promo_line",
        "estimated_uplift_ratio",
        "documented_uplift_ratio",
        "unit_margin_normal",
        "unit_margin_promo",
        "gross_promo_margin_eur",
        "pullforward_cost_eur",
        "net_promo_margin_eur",
        "is_underperforming",
    ).sort("net_promo_margin_eur")
