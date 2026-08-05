"""Margin-impact simulation of a price change, per category.

Constant-elasticity demand response: `Q1 = Q0 * (P1 / P0) ** beta`, the
standard functional form implied by the log-log model fit in `model.py`
(the same equation whose log gives back `log(Q1/Q0) = beta * log(P1/P0)`).
`P0`/`Q0`/unit cost are each category's most recent full year (2025)
average, at `dev` scale -- every EUR figure this produces must be read at
that scale (docs/business/parameters.md's scaling rule), never compared
to the EUR 8.4 B full-scale narrative.

Swept over +/-20% in 2-point-percent steps, wide enough to show the curve
bending over (visualization-guide.md's "elasticity curve, price, demand,
margin, optimal point") without extrapolating so far the constant-
elasticity assumption becomes unreasonable.
"""

from __future__ import annotations

import polars as pl

from .panel import decimals_to_float

PRICE_CHANGE_STEPS_PCT = list(range(-20, 21, 2))

_CATEGORY_BASELINE_QUERY = """
    select
        p.category,
        sum(f.gross_sales_amount_eur) / nullif(sum(f.sold_quantity), 0) as price_eur,
        sum(f.sold_quantity) as annual_quantity,
        sum(f.cost_amount_eur) / nullif(sum(f.sold_quantity), 0) as unit_cost_eur
    from core.fact_sales_line f
    inner join core.dim_date d on f.date_key = d.date_key
    inner join core.dim_product p on f.product_key = p.product_key
    where p.category is not null and d.year = ?
    group by 1
"""


def fetch_category_baseline(con, year: int) -> pl.DataFrame:
    """`year` (docs/business/parameters.md's HISTORY_END.year, the most
    recent full calendar year of history): price, annual quantity and
    unit cost per category, used as (P0, Q0, cost) for the simulation.
    Not derived from `current_date` -- `dim_date` is a full 2020-2029
    calendar spine (docs/catalogs/conformed-dimensions.md), so that would
    silently pick up years with no fact data at all once the wall-clock
    date rolls past `HISTORY_END`.
    """
    return decimals_to_float(con.execute(_CATEGORY_BASELINE_QUERY, [year]).pl())


def simulate_margin_curve(
    baseline: pl.DataFrame,
    elasticity: pl.DataFrame,
    steps_pct: list[int] = PRICE_CHANGE_STEPS_PCT,
) -> pl.DataFrame:
    """One row per category per simulated price-change step.

    Only categories with a negative beta_price get a simulation -- a
    non-negative elasticity has no well-defined revenue-maximising price
    under this model (revenue would rise without bound as price rises),
    so it is excluded rather than silently producing a nonsensical
    "optimal point" (see README's Method section for the categories this
    affects and why).
    """
    joined = baseline.join(elasticity.select("category", "beta_price"), on="category")
    usable = joined.filter(pl.col("beta_price") < 0)

    rows = []
    for row in usable.iter_rows(named=True):
        p0, q0, cost, beta = (
            row["price_eur"],
            row["annual_quantity"],
            row["unit_cost_eur"],
            row["beta_price"],
        )
        for pct in steps_pct:
            change = pct / 100.0
            p1 = p0 * (1 + change)
            q1 = q0 * (1 + change) ** beta
            revenue = p1 * q1
            margin = (p1 - cost) * q1
            baseline_margin = (p0 - cost) * q0
            rows.append(
                {
                    "category": row["category"],
                    "price_change_pct": pct,
                    "price_eur": p1,
                    "quantity": q1,
                    "revenue_eur": revenue,
                    "margin_eur": margin,
                    "margin_change_eur": margin - baseline_margin,
                }
            )
    curve = pl.DataFrame(rows)
    if curve.is_empty():
        return curve
    optimal_idx = curve.group_by("category").agg(
        pl.col("margin_eur").arg_max().alias("optimal_row")
    )
    curve = curve.with_columns(pl.int_range(pl.len()).over("category").alias("row_in_category"))
    curve = (
        curve.join(optimal_idx, on="category")
        .with_columns((pl.col("row_in_category") == pl.col("optimal_row")).alias("is_optimal"))
        .drop("row_in_category", "optimal_row")
    )
    return curve


def summarize_margin_opportunity(curve: pl.DataFrame) -> pl.DataFrame:
    """One row per category: the optimal price change and its margin
    upside in EUR versus staying at the current price (0% change)."""
    if curve.is_empty():
        return curve
    optimal = curve.filter(pl.col("is_optimal")).select(
        "category",
        "price_change_pct",
        "price_eur",
        "quantity",
        "revenue_eur",
        "margin_eur",
        "margin_change_eur",
    )
    return optimal.sort("margin_change_eur", descending=True)
