"""Rolling-origin backtest orchestrator.

"Rolling origin, never a random split" (same governing rule EATP-016/017
applied): each origin trains only on data up to that point in time and
evaluates on the 42 days strictly after it, exactly like the production
forecast will.

Origins are spaced `step_days` apart (default 182 = 26 weeks, the same
cadence EATP-016 used), starting once `min_history_days` (default 365 -- one
full seasonal cycle, so weekly *and* annual seasonality both have a chance
to be learned before the first origin) of history exists, and stopping once
42 days of actuals are no longer available to score against. Non-overlapping
by design, same reasoning as EATP-016's own docstring: WAPE/MAPE over
42-day windows are already aggregates, and weekly-spaced origins would
mostly add correlated windows rather than new information.
"""

from __future__ import annotations

import time
from datetime import date

import polars as pl

from ..features import panel as panel_mod
from ..models import baseline, lgbm
from .metrics import summarize

DEFAULT_HORIZONS = range(1, 43)
MIN_HISTORY_DAYS = 365
STEP_DAYS = 182


def make_origins(
    max_day_index: int, horizons: range, min_history_days: int, step_days: int
) -> list[int]:
    max_horizon = max(horizons)
    origins = []
    d = min_history_days
    while d + max_horizon <= max_day_index:
        origins.append(d)
        d += step_days
    return origins


def build_backtest_panel(con, history_start: date, history_end: date) -> pl.DataFrame:
    raw = panel_mod.fetch_raw(con)
    spine = panel_mod.build_date_spine(con, history_start, history_end)
    grid = panel_mod.build_full_grid(raw, spine)
    feat = panel_mod.add_features(grid, history_start)
    feat = baseline.add_seasonal_naive_forecasts(feat, DEFAULT_HORIZONS)
    feat = baseline.add_actuals(feat, DEFAULT_HORIZONS)
    return feat


def run_backtest(
    feat: pl.DataFrame,
    horizons: range = DEFAULT_HORIZONS,
    min_history_days: int = MIN_HISTORY_DAYS,
    step_days: int = STEP_DAYS,
    log=print,
) -> pl.DataFrame:
    type_idx, key_idx, attr_idx = lgbm.build_index_maps(feat)
    max_day_index = feat["day_index"].max()
    origins = make_origins(max_day_index, horizons, min_history_days, step_days)
    log(f"Backtest origins ({len(origins)}): {origins}")

    all_results: list[pl.DataFrame] = []
    for i, origin in enumerate(origins):
        t0 = time.time()
        origin_row = feat.filter(pl.col("day_index") == origin)

        baseline_frames = [
            origin_row.select(
                "series_type",
                "series_key",
                pl.lit(h).alias("horizon"),
                pl.col(f"actual_h{h}").alias("actual"),
                pl.col(f"baseline_h{h}").alias("forecast"),
                pl.lit("seasonal_naive").alias("model"),
                pl.lit(origin).alias("origin_day_index"),
            )
            for h in horizons
        ]
        all_results.append(pl.concat(baseline_frames))

        lgbm_frames = []
        for h in horizons:
            fc = lgbm.backtest_forecast(feat, origin, h, type_idx, key_idx, attr_idx)
            actual_col = origin_row.select(
                "series_type", "series_key", pl.col(f"actual_h{h}").alias("actual")
            )
            merged = fc.join(actual_col, on=["series_type", "series_key"], how="inner").select(
                "series_type",
                "series_key",
                pl.lit(h).alias("horizon"),
                "actual",
                "forecast",
                pl.lit("lightgbm").alias("model"),
                pl.lit(origin).alias("origin_day_index"),
            )
            lgbm_frames.append(merged)
        all_results.append(pl.concat(lgbm_frames))

        log(f"origin day_index={origin} ({i + 1}/{len(origins)}) done in {time.time() - t0:.1f}s")

    results = pl.concat(all_results, how="diagonal_relaxed")
    return results.filter(pl.col("actual").is_not_null())


def run_and_summarize(
    con, history_start: date, history_end: date, log=print
) -> tuple[pl.DataFrame, pl.DataFrame]:
    feat = build_backtest_panel(con, history_start, history_end)
    results = run_backtest(feat, log=log)
    summary = summarize(results)
    return results, summary
