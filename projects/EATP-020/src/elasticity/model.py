"""Log-log OLS price elasticity, with confidence intervals.

`log(Q) = beta_0 + beta_price * log(P) + controls`. `beta_price` is the
price elasticity of demand by construction (a 1% change in P is
associated with a beta_price% change in Q). Controls separate the price
effect from three other things that move at the same time in this
warehouse: a linear trend (real revenue growth, +6.2%/year, unrelated to
price -- docs/business/parameters.md), calendar seasonality (December
+38%, August -12%), and promotional intensity (a promotional line's own
quantity uplift, unrelated to the base-price change this regression is
trying to isolate -- see docs/engineering/synthetic-data.md's
`_PROMO_UPLIFT_BY_CATEGORY`).

Category-week panels never have a zero-quantity week at `dev` scale
(verified in panel.py's own docstring), so plain OLS on logs is valid.
Key-SKU-month panels are restricted to SKUs with a sale in every month
they were active (panel.py's candidate selection), so the same holds
there too -- no Poisson/zero-inflation handling is needed for either
grain.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import polars as pl
import statsmodels.api as sm

CONFIDENCE_LEVEL = 0.95


@dataclass(frozen=True)
class ElasticityEstimate:
    beta_price: float
    ci_low: float
    ci_high: float
    p_value: float
    r_squared: float
    n_obs: int
    is_plausible: bool
    note: str


def _to_float(series: pl.Series) -> np.ndarray:
    """DuckDB's `sum(bigint)`/decimal arithmetic comes back through `.pl()`
    as Decimal128, which numpy's ufuncs (`log`, etc.) cannot operate on
    directly."""
    return series.cast(pl.Float64).to_numpy()


def _design_matrix(df: pl.DataFrame, control_cols: list[str]) -> tuple[np.ndarray, np.ndarray]:
    y = np.log(_to_float(df["sold_quantity"]))
    log_price = np.log(_to_float(df["price_eur"]))
    controls = [_to_float(df[c]) for c in control_cols]
    x = np.column_stack([log_price, *controls])
    x = sm.add_constant(x)
    return y, x


def fit_elasticity(
    df: pl.DataFrame,
    control_cols: list[str],
    plausible_range: tuple[float, float] = (-5.0, 0.0),
) -> ElasticityEstimate:
    """Fit one log-log OLS regression and report the price coefficient.

    `plausible_range` follows the charter's acceptance criterion --
    "estimates are negative and plausible". A retail category elasticity
    outside roughly [-5, 0] (near-inelastic staples through fairly elastic
    discretionary goods) is flagged, not silently accepted.
    """
    y, x = _design_matrix(df, control_cols)
    result = sm.OLS(y, x).fit(cov_type="HC1")

    beta_price = float(result.params[1])
    ci_low, ci_high = result.conf_int(alpha=1 - CONFIDENCE_LEVEL)[1]
    p_value = float(result.pvalues[1])
    is_plausible = plausible_range[0] <= beta_price <= plausible_range[1]

    note = ""
    if beta_price > 0:
        note = (
            "Positive point estimate. At dev scale, category price is a "
            "quantity-weighted average across ~5,600 idiosyncratically "
            "repriced SKUs, so its week-to-week variation is small "
            "(~3-4% coefficient of variation) relative to demand noise -- "
            "see README's Method section for the full investigation."
        )
    elif not is_plausible:
        note = f"Outside the plausible range {plausible_range}; investigate before using."

    return ElasticityEstimate(
        beta_price=beta_price,
        ci_low=float(ci_low),
        ci_high=float(ci_high),
        p_value=p_value,
        r_squared=float(result.rsquared),
        n_obs=int(result.nobs),
        is_plausible=is_plausible,
        note=note,
    )


CATEGORY_CONTROL_COLS = [
    "day_index",
    "is_december",
    "is_august",
    "promo_share",
    *[f"is_dow_{dow}" for dow in range(2, 8)],
]

SKU_CONTROL_COLS = [
    "month_index",
    "is_december",
    "is_august",
    "promo_share",
]


def estimate_category_elasticity(
    panel: pl.DataFrame, control_cols: list[str] = CATEGORY_CONTROL_COLS
) -> pl.DataFrame:
    rows = []
    for category in sorted(panel["category"].unique().to_list()):
        sub = panel.filter(pl.col("category") == category)
        est = fit_elasticity(sub, control_cols)
        rows.append(
            {
                "category": category,
                "beta_price": est.beta_price,
                "ci_low": est.ci_low,
                "ci_high": est.ci_high,
                "p_value": est.p_value,
                "r_squared": est.r_squared,
                "n_obs": est.n_obs,
                "is_plausible": est.is_plausible,
                "note": est.note,
            }
        )
    return pl.DataFrame(rows)


def estimate_sku_elasticity(panel: pl.DataFrame, sku_meta: pl.DataFrame) -> pl.DataFrame:
    rows = []
    for product_key in panel["product_key"].unique().to_list():
        sub = panel.filter(pl.col("product_key") == product_key)
        if sub.height < 12:
            continue
        est = fit_elasticity(sub, SKU_CONTROL_COLS)
        meta = sku_meta.filter(pl.col("product_key") == product_key).row(0, named=True)
        rows.append(
            {
                "category": meta["category"],
                "product_key": product_key,
                "product_id": meta["product_id"],
                "product_name": meta["product_name"],
                "beta_price": est.beta_price,
                "ci_low": est.ci_low,
                "ci_high": est.ci_high,
                "p_value": est.p_value,
                "r_squared": est.r_squared,
                "n_obs": est.n_obs,
                "is_plausible": est.is_plausible,
                "note": est.note,
            }
        )
    return pl.DataFrame(rows)
