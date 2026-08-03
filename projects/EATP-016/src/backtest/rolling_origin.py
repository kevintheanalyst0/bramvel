"""Rolling-origin backtest orchestrator.

"Rolling origin, never a random split" (roadmap/charters/EATP-016.md
acceptance criteria): each origin trains only on data up to that point in
time and evaluates on the 13 weeks strictly after it, exactly like the
production forecast will. Never a shuffled train/test split, which would
let a model see weeks after the ones it is scored on.

Origins are spaced `step_weeks` apart (default 26 = half a year), starting
once `min_history_weeks` (default 104 = two seasonal cycles, Holt-Winters'
own minimum) of history exists, and stopping once 13 weeks of actuals are
no longer available to score against. This is a non-overlapping-window
design, not a check every single week -- WAPE/MAPE over 13-week windows are
already aggregates; scoring every week would mostly add correlated origins
(consecutive origins overlap all but one week of their horizon) rather than
new information, at a cost of 13x-52x more Holt-Winters fits. 6 origins at
`dev` scale span 2023-2025, three full years of the five-year history.
"""

from __future__ import annotations

import time
from datetime import date

import polars as pl

from ..features import panel as panel_mod
from ..models import baseline, ets, lgbm
from .metrics import summarize

DEFAULT_HORIZONS = range(1, 14)
MIN_HISTORY_WEEKS = 2 * 52
STEP_WEEKS = 26


def make_origins(
    max_week_index: int, horizons: range, min_history_weeks: int, step_weeks: int
) -> list[int]:
    max_horizon = max(horizons)
    origins = []
    w = min_history_weeks
    while w + max_horizon <= max_week_index:
        origins.append(w)
        w += step_weeks
    return origins


def build_backtest_panel(con, history_start: date, history_end: date) -> pl.DataFrame:
    raw = panel_mod.fetch_raw_weekly(con)
    spine = panel_mod.build_week_spine(con, history_start, history_end)
    grid = panel_mod.build_full_grid(raw, spine)
    feat = panel_mod.add_features(grid, history_start)
    feat = baseline.add_seasonal_naive_forecasts(feat, DEFAULT_HORIZONS)
    feat = baseline.add_actuals(feat, DEFAULT_HORIZONS)
    return feat


def run_backtest(
    feat: pl.DataFrame,
    horizons: range = DEFAULT_HORIZONS,
    min_history_weeks: int = MIN_HISTORY_WEEKS,
    step_weeks: int = STEP_WEEKS,
    n_jobs: int = -1,
    log=print,
) -> pl.DataFrame:
    store_idx, category_idx = lgbm.build_index_maps(feat)
    max_week_index = feat["week_index"].max()
    origins = make_origins(max_week_index, horizons, min_history_weeks, step_weeks)
    log(f"Backtest origins ({len(origins)}): {origins}")

    all_results: list[pl.DataFrame] = []
    for i, origin in enumerate(origins):
        t0 = time.time()
        origin_row = feat.filter(pl.col("week_index") == origin)

        baseline_frames = [
            origin_row.select(
                "store_key",
                "category",
                pl.lit(h).alias("horizon"),
                pl.col(f"actual_h{h}").alias("actual"),
                pl.col(f"baseline_h{h}").alias("forecast"),
                pl.lit("seasonal_naive").alias("model"),
                pl.lit(origin).alias("origin_week_index"),
            )
            for h in horizons
        ]
        all_results.append(pl.concat(baseline_frames))

        lgbm_frames = []
        for h in horizons:
            fc = lgbm.backtest_forecast(feat, origin, h, store_idx, category_idx)
            actual_col = origin_row.select(
                "store_key", "category", pl.col(f"actual_h{h}").alias("actual")
            )
            merged = fc.join(actual_col, on=["store_key", "category"], how="inner").select(
                "store_key",
                "category",
                pl.lit(h).alias("horizon"),
                "actual",
                "forecast",
                pl.lit("lightgbm").alias("model"),
                pl.lit(origin).alias("origin_week_index"),
            )
            lgbm_frames.append(merged)
        all_results.append(pl.concat(lgbm_frames))

        ets_fc = ets.backtest_forecast(feat, origin, max(horizons), n_jobs=n_jobs)
        actual_long = pl.concat(
            [
                origin_row.select(
                    "store_key",
                    "category",
                    pl.lit(h).alias("horizon"),
                    pl.col(f"actual_h{h}").alias("actual"),
                )
                for h in horizons
            ]
        )
        ets_merged = ets_fc.join(
            actual_long, on=["store_key", "category", "horizon"], how="inner"
        ).with_columns(
            pl.lit("holt_winters").alias("model"), pl.lit(origin).alias("origin_week_index")
        )
        all_results.append(ets_merged)

        log(f"origin week_index={origin} ({i + 1}/{len(origins)}) done in {time.time() - t0:.1f}s")

    results = pl.concat(all_results, how="diagonal_relaxed")
    return results.filter(pl.col("actual").is_not_null())


def run_and_summarize(
    con, history_start: date, history_end: date, log=print
) -> tuple[pl.DataFrame, pl.DataFrame]:
    feat = build_backtest_panel(con, history_start, history_end)
    results = run_backtest(feat, log=log)
    summary = summarize(results)
    return results, summary
