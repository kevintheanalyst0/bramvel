"""MAPE, WAPE and prediction-interval coverage, at both the numpy-array
level (unit tests) and the polars-frame level (backtest summary tables).

Same MAPE/WAPE definitions as EATP-016's backtest/metrics.py -- not a
business KPI, so not in docs/catalogs/kpi-catalog.md.
"""

from __future__ import annotations

import numpy as np
import polars as pl


def mape(actual: np.ndarray, forecast: np.ndarray) -> float:
    actual = np.asarray(actual, dtype=float)
    forecast = np.asarray(forecast, dtype=float)
    mask = actual > 0
    if not mask.any():
        return float("nan")
    return float(np.mean(np.abs(actual[mask] - forecast[mask]) / actual[mask]))


def wape(actual: np.ndarray, forecast: np.ndarray) -> float:
    actual = np.asarray(actual, dtype=float)
    forecast = np.asarray(forecast, dtype=float)
    denom = np.sum(np.abs(actual))
    if denom == 0:
        return float("nan")
    return float(np.sum(np.abs(actual - forecast)) / denom)


def coverage_rate(actual: np.ndarray, lower: np.ndarray, upper: np.ndarray) -> float:
    """Fraction of actuals falling inside [lower, upper] -- the calibration
    check the charter's "roughly 80% of actuals fall inside the 80%
    interval" acceptance criterion asks for.
    """
    actual = np.asarray(actual, dtype=float)
    lower = np.asarray(lower, dtype=float)
    upper = np.asarray(upper, dtype=float)
    return float(np.mean((actual >= lower) & (actual <= upper)))


def summarize(results: pl.DataFrame) -> pl.DataFrame:
    """WAPE/MAPE by model, promo/non-promo and horizon, from a long-format
    results frame with columns model, is_promo_week, horizon, actual,
    forecast. Emits is_promo_week="ALL" and horizon=0 rollups, same
    pattern as EATP-016's metrics.summarize.
    """
    df = results.with_columns(
        (pl.col("actual") - pl.col("forecast")).abs().alias("abs_error")
    ).with_columns(
        pl.when(pl.col("actual") > 0)
        .then(pl.col("abs_error") / pl.col("actual"))
        .otherwise(None)
        .alias("ape")
    )

    def _agg(frame: pl.DataFrame) -> pl.DataFrame:
        return (
            frame.group_by(["model", "is_promo_week", "horizon"])
            .agg(
                pl.col("abs_error").sum().alias("sum_abs_error"),
                pl.col("actual").abs().sum().alias("sum_actual"),
                pl.col("ape").mean().alias("mape"),
                pl.len().alias("n"),
            )
            .with_columns((pl.col("sum_abs_error") / pl.col("sum_actual")).alias("wape"))
            .select("model", "is_promo_week", "horizon", "wape", "mape", "n")
        )

    by_promo_horizon = _agg(df)
    by_horizon_all_promo = _agg(df.with_columns(pl.lit("ALL").alias("is_promo_week")))
    by_promo_all_horizons = _agg(df.with_columns(pl.lit(0).alias("horizon")))
    grand_total = _agg(
        df.with_columns(pl.lit("ALL").alias("is_promo_week"), pl.lit(0).alias("horizon"))
    )

    return (
        pl.concat(
            [by_promo_horizon, by_horizon_all_promo, by_promo_all_horizons, grand_total],
            how="diagonal_relaxed",
        )
        .unique(subset=["model", "is_promo_week", "horizon"])
        .sort(["model", "is_promo_week", "horizon"])
    )
