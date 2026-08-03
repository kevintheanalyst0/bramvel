"""Holt-Winters exponential smoothing -- the second competing model.

Fit independently per (store_key, category) series (unlike LightGBM's
pooled-global approach), giving genuinely different modelling assumptions
to compare against the same baseline: each series' own level/trend/
seasonal state, versus LightGBM's shared tree structure across all series.

statsmodels' `ExponentialSmoothing.forecast(horizon)` produces every
horizon in one fit (recursive under the hood, but that recursion is the
model's own documented multi-step mechanism, not an artefact introduced by
this project) -- so, unlike LightGBM, this needs one fit per series per
origin, not one per series per horizon.
"""

from __future__ import annotations

import warnings

import numpy as np
import polars as pl
from joblib import Parallel, delayed
from statsmodels.tsa.holtwinters import ExponentialSmoothing

SEASONAL_PERIOD_WEEKS = 52
MIN_HISTORY_WEEKS = 2 * SEASONAL_PERIOD_WEEKS


def _fit_one_series(values: np.ndarray, horizon: int) -> np.ndarray:
    """Point forecast for `horizon` steps ahead. Falls back to a flat
    trailing-4-week average when Holt-Winters fails to fit -- a genuinely
    flat or all-zero series (common at `dev` scale for a slow store-
    category pair) can make the optimizer fail to converge or raise on
    degenerate input; the fallback keeps the backtest running rather than
    dropping the series from the comparison.
    """
    values = np.asarray(values, dtype=float)
    if len(values) < MIN_HISTORY_WEEKS or np.all(values == values[0]):
        return np.full(horizon, values[-4:].mean())
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            model = ExponentialSmoothing(
                values,
                trend="add",
                seasonal="add",
                seasonal_periods=SEASONAL_PERIOD_WEEKS,
                initialization_method="estimated",
            )
            fit = model.fit(optimized=True)
            forecast = fit.forecast(horizon)
        if not np.all(np.isfinite(forecast)):
            raise ValueError("non-finite forecast")
        return np.clip(forecast, 0, None)
    except Exception:
        return np.full(horizon, values[-4:].mean())


def _fit_one_series_with_ci(
    values: np.ndarray, horizon: int, alpha: float, n_sims: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Point forecast plus a (1 - alpha) simulated confidence interval.

    Holt-Winters (as opposed to full state-space ETS) has no closed-form
    prediction interval, so this uses `simulate()` -- the documented
    statsmodels approach -- and takes empirical quantiles across simulated
    paths.
    """
    values = np.asarray(values, dtype=float)
    if len(values) < MIN_HISTORY_WEEKS or np.all(values == values[0]):
        point = np.full(horizon, values[-4:].mean())
        return point, point, point
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            model = ExponentialSmoothing(
                values,
                trend="add",
                seasonal="add",
                seasonal_periods=SEASONAL_PERIOD_WEEKS,
                initialization_method="estimated",
            )
            fit = model.fit(optimized=True)
            point = fit.forecast(horizon)
            sims = fit.simulate(horizon, repetitions=n_sims, error="add")
        sims = np.clip(sims, 0, None)
        lower = np.quantile(sims, alpha / 2, axis=1)
        upper = np.quantile(sims, 1 - alpha / 2, axis=1)
        point = np.clip(point, 0, None)
        if not (
            np.all(np.isfinite(point)) and np.all(np.isfinite(lower)) and np.all(np.isfinite(upper))
        ):
            raise ValueError("non-finite forecast")
        return point, lower, upper
    except Exception:
        point = np.full(horizon, values[-4:].mean())
        return point, point, point


def backtest_forecast(
    feat: pl.DataFrame, origin_week_index: int, horizon: int, n_jobs: int = -1
) -> pl.DataFrame:
    """One Holt-Winters fit per (store_key, category) series using history
    up to `origin_week_index`, forecasting `horizon` steps ahead. Returns
    one row per series per horizon step (long format, matching the
    baseline/LightGBM backtest output shape).
    """
    history = feat.filter(pl.col("week_index") <= origin_week_index).sort(
        ["store_key", "category", "week_start_date"]
    )
    groups = history.partition_by(["store_key", "category"], maintain_order=True)

    def _run(g: pl.DataFrame):
        store_key = g["store_key"][0]
        category = g["category"][0]
        forecast = _fit_one_series(g["net_sales_amount_eur"].to_numpy(), horizon)
        return store_key, category, forecast

    results = Parallel(n_jobs=n_jobs, prefer="processes")(delayed(_run)(g) for g in groups)

    rows = {"store_key": [], "category": [], "horizon": [], "forecast": []}
    for store_key, category, forecast in results:
        for h_idx, value in enumerate(forecast, start=1):
            rows["store_key"].append(store_key)
            rows["category"].append(category)
            rows["horizon"].append(h_idx)
            rows["forecast"].append(value)
    return pl.DataFrame(rows)


def final_forecast_with_ci(
    feat: pl.DataFrame, horizon: int, alpha: float = 0.2, n_sims: int = 200, n_jobs: int = -1
) -> pl.DataFrame:
    """Production forecast: full history, one fit per series, point + CI."""
    groups = feat.sort(["store_key", "category", "week_start_date"]).partition_by(
        ["store_key", "category"], maintain_order=True
    )

    def _run(g: pl.DataFrame):
        store_key = g["store_key"][0]
        category = g["category"][0]
        point, lower, upper = _fit_one_series_with_ci(
            g["net_sales_amount_eur"].to_numpy(), horizon, alpha, n_sims
        )
        return store_key, category, point, lower, upper

    results = Parallel(n_jobs=n_jobs, prefer="processes")(delayed(_run)(g) for g in groups)

    rows = {
        "store_key": [],
        "category": [],
        "horizon": [],
        "forecast": [],
        "forecast_lower": [],
        "forecast_upper": [],
    }
    for store_key, category, point, lower, upper in results:
        for h_idx in range(horizon):
            rows["store_key"].append(store_key)
            rows["category"].append(category)
            rows["horizon"].append(h_idx + 1)
            rows["forecast"].append(point[h_idx])
            rows["forecast_lower"].append(lower[h_idx])
            rows["forecast_upper"].append(upper[h_idx])
    return pl.DataFrame(rows)
