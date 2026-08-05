"""MAPE and WAPE, at both the numpy-array level (unit tests) and the
polars-frame level (backtest summary tables).

docs/catalogs/kpi-catalog.md has no MAPE/WAPE entries -- accuracy metrics
for a model backtest are not business KPIs, so they are defined here, in
the project that needs them, not added to the catalog (same precedent as
EATP-016/017/020's own copy of this file).
"""

from __future__ import annotations

import numpy as np
import polars as pl


def mape(actual: np.ndarray, forecast: np.ndarray) -> float:
    """Mean Absolute Percentage Error, over rows where actual > 0 only --
    undefined (division by zero) otherwise. WAPE is the primary metric for
    exactly this reason; MAPE is reported alongside it, not in place of it.
    """
    actual = np.asarray(actual, dtype=float)
    forecast = np.asarray(forecast, dtype=float)
    mask = actual > 0
    if not mask.any():
        return float("nan")
    return float(np.mean(np.abs(actual[mask] - forecast[mask]) / actual[mask]))


def wape(actual: np.ndarray, forecast: np.ndarray) -> float:
    """Weighted Absolute Percentage Error = sum(|error|) / sum(|actual|).

    Well-defined even when individual days are zero, unlike MAPE -- the
    reason this is the metric the acceptance criteria hinge the
    baseline-beating test on.
    """
    actual = np.asarray(actual, dtype=float)
    forecast = np.asarray(forecast, dtype=float)
    denom = np.sum(np.abs(actual))
    if denom == 0:
        return float("nan")
    return float(np.sum(np.abs(actual - forecast)) / denom)


def summarize(results: pl.DataFrame) -> pl.DataFrame:
    """MAPE and WAPE by model, series_type and horizon, from a long-format
    results frame with columns model, series_type, horizon, actual,
    forecast.

    Also emits series_type="ALL" rows (every stream pooled, per model and
    horizon) and horizon=0 rows (every horizon pooled, per model and
    series_type) so the dashboard and README can show both breakdowns
    without recomputing from raw results twice.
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
            frame.group_by(["model", "series_type", "horizon"])
            .agg(
                pl.col("abs_error").sum().alias("sum_abs_error"),
                pl.col("actual").abs().sum().alias("sum_actual"),
                pl.col("ape").mean().alias("mape"),
                pl.len().alias("n"),
            )
            .with_columns((pl.col("sum_abs_error") / pl.col("sum_actual")).alias("wape"))
            .select("model", "series_type", "horizon", "wape", "mape", "n")
        )

    by_type_horizon = _agg(df)
    by_horizon_all_types = _agg(df.with_columns(pl.lit("ALL").alias("series_type")))
    by_type_all_horizons = _agg(df.with_columns(pl.lit(0).alias("horizon")))
    grand_total = _agg(
        df.with_columns(pl.lit("ALL").alias("series_type"), pl.lit(0).alias("horizon"))
    )

    return (
        pl.concat(
            [by_type_horizon, by_horizon_all_types, by_type_all_horizons, grand_total],
            how="diagonal_relaxed",
        )
        .unique(subset=["model", "series_type", "horizon"])
        .sort(["model", "series_type", "horizon"])
    )
