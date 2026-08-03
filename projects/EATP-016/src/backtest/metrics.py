"""MAPE and WAPE, at both the numpy-array level (unit tests) and the
polars-frame level (backtest summary tables).

docs/catalogs/kpi-catalog.md has no MAPE/WAPE entries -- accuracy metrics
for a model backtest are not business KPIs, so they are defined here, in
the project that needs them, not added to the catalog.
"""

from __future__ import annotations

import numpy as np
import polars as pl


def mape(actual: np.ndarray, forecast: np.ndarray) -> float:
    """Mean Absolute Percentage Error, over rows where actual > 0 only --
    undefined (division by zero) otherwise. WAPE is the primary metric for
    exactly this reason; MAPE is reported alongside it per the charter, not
    in place of it.
    """
    actual = np.asarray(actual, dtype=float)
    forecast = np.asarray(forecast, dtype=float)
    mask = actual > 0
    if not mask.any():
        return float("nan")
    return float(np.mean(np.abs(actual[mask] - forecast[mask]) / actual[mask]))


def wape(actual: np.ndarray, forecast: np.ndarray) -> float:
    """Weighted Absolute Percentage Error = sum(|error|) / sum(|actual|).

    Well-defined even when individual weeks are zero, unlike MAPE -- the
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
    """MAPE and WAPE by model, category and horizon, from a long-format
    results frame with columns model, category, horizon, actual, forecast.

    Also emits category="ALL" rows (every category pooled, per model and
    horizon) and horizon=0 rows (every horizon pooled, per model and
    category) so the dashboard and README can show both breakdowns the
    charter requires without recomputing from raw results twice.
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
            frame.group_by(["model", "category", "horizon"])
            .agg(
                pl.col("abs_error").sum().alias("sum_abs_error"),
                pl.col("actual").abs().sum().alias("sum_actual"),
                pl.col("ape").mean().alias("mape"),
                pl.len().alias("n"),
            )
            .with_columns((pl.col("sum_abs_error") / pl.col("sum_actual")).alias("wape"))
            .select("model", "category", "horizon", "wape", "mape", "n")
        )

    by_cat_horizon = _agg(df)
    by_horizon_all_cats = _agg(df.with_columns(pl.lit("ALL").alias("category")))
    by_cat_all_horizons = _agg(df.with_columns(pl.lit(0).alias("horizon")))
    grand_total = _agg(df.with_columns(pl.lit("ALL").alias("category"), pl.lit(0).alias("horizon")))

    return (
        pl.concat(
            [by_cat_horizon, by_horizon_all_cats, by_cat_all_horizons, grand_total],
            how="diagonal_relaxed",
        )
        .unique(subset=["model", "category", "horizon"])
        .sort(["model", "category", "horizon"])
    )
