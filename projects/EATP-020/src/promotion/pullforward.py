"""Promotional lift net of pull-forward, per category.

Pull-forward (a promotion pulling forward demand that would have
happened anyway, so the following period reads artificially low) can
only be tested as a *time-series* question: does a week with unusually
high promotional intensity predict a demand shortfall in the following
weeks? `lift.py`'s line-level comparison cannot see this -- it has no
time axis.

Method, in two steps:

1. Fit a seasonal baseline (`log(quantity) ~ trend + week_sin/cos +
   December/August`, no price, no promo) per category on the weekly
   panel; take the residual `resid_t` = actual - fitted. This
   deseasonalizes demand so promotional weeks are compared to what that
   week would normally look like, not to the raw series.
2. Regress `resid_t` on `promo_share_t` (demeaned) for the contemporaneous
   ("gross") effect, and regress the *sum* of `resid_{t+1..t+3}` on
   `promo_share_t` for the "post-promo" effect. Net incremental effect =
   gross + post-promo (post-promo is a cost when negative).

`is_promotional` is assigned i.i.d. per line, uncorrelated across time
(`_PROMOTIONAL_LINE_RATE`, no campaign structure --
`bramvel_platform/source_systems/entities/sales_transaction.py`), so a
promo-share coefficient statistically indistinguishable from zero, in
either direction, is the expected, honest result this method should
produce here -- not a defect in the test.
"""

from __future__ import annotations

import numpy as np
import polars as pl
import statsmodels.api as sm

CONFIDENCE_LEVEL = 0.95
POST_WINDOW_WEEKS = 3
SEASONAL_PERIOD_WEEKS = 52

_BASELINE_CONTROL_COLS = ["week_index", "week_sin", "week_cos", "is_december", "is_august"]


def _to_float(series: pl.Series) -> np.ndarray:
    return series.cast(pl.Float64).to_numpy()


def _add_residuals(df: pl.DataFrame) -> pl.DataFrame:
    y = np.log(_to_float(df["sold_quantity"]))
    x = sm.add_constant(np.column_stack([_to_float(df[c]) for c in _BASELINE_CONTROL_COLS]))
    fitted = sm.OLS(y, x).fit().fittedvalues
    return df.with_columns(pl.Series("resid", y - fitted))


def _add_post_window_sum(df: pl.DataFrame, window: int) -> pl.DataFrame:
    df = df.sort("week_start_date")
    post_sum = pl.sum_horizontal([pl.col("resid").shift(-h) for h in range(1, window + 1)])
    return df.with_columns(post_sum.alias("post_resid_sum"))


def estimate_pullforward(panel: pl.DataFrame, window: int = POST_WINDOW_WEEKS) -> pl.DataFrame:
    rows = []
    for category in sorted(panel["category"].unique().to_list()):
        sub = panel.filter(pl.col("category") == category)
        sub = _add_residuals(sub)
        sub = _add_post_window_sum(sub, window)
        usable = sub.drop_nulls("post_resid_sum")

        promo_share = _to_float(sub["promo_share"])
        promo_share_demeaned = promo_share - promo_share.mean()
        resid = _to_float(sub["resid"])

        contemp = sm.OLS(resid, sm.add_constant(promo_share_demeaned)).fit(cov_type="HC1")
        gross_coef, gross_p = float(contemp.params[1]), float(contemp.pvalues[1])

        promo_share_usable = _to_float(usable["promo_share"])
        promo_share_usable_demeaned = promo_share_usable - promo_share_usable.mean()
        post_resid = _to_float(usable["post_resid_sum"])
        forward = sm.OLS(post_resid, sm.add_constant(promo_share_usable_demeaned)).fit(
            cov_type="HC1"
        )
        forward_coef, forward_p = float(forward.params[1]), float(forward.pvalues[1])

        rows.append(
            {
                "category": category,
                "gross_lift_coef": gross_coef,
                "gross_lift_p_value": gross_p,
                "post_promo_coef": forward_coef,
                "post_promo_p_value": forward_p,
                "net_lift_coef": gross_coef + forward_coef,
                "post_window_weeks": window,
                "n_obs": sub.height,
            }
        )
    return pl.DataFrame(rows)
