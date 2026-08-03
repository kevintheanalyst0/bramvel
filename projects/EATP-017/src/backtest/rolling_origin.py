"""Rolling-origin backtest orchestrator for the SKU-store-week demand model.

Horizon is 1-4 weeks (not EATP-016's 13): the charter frames this project
around "the grain replenishment actually needs", and replenishment cycles
operate on a much shorter lead time than the store-category revenue
forecast EATP-016 produces. Origins are 3, spaced across 2023-2025 (week
index 130/182/234, the same later portion of history EATP-016's own
origins covered) -- fewer than EATP-016's 6 because this project's global
pooled model retrains on a training set that grows to millions of rows per
origin (unlike EATP-016's per-series Holt-Winters, there is no per-series
minimum-history requirement forcing origins to start late).
"""

from __future__ import annotations

import time
from datetime import date, timedelta

import polars as pl

from ..features import panel as panel_mod
from ..models import baseline, lgbm
from .metrics import summarize

DEFAULT_HORIZONS = range(1, 5)
ORIGINS = (130, 182, 234)


def build_backtest_panel(con, history_start: date, history_end: date) -> pl.DataFrame:
    raw = panel_mod.fetch_raw_weekly(con)
    store_attrs = panel_mod.fetch_store_attributes(con)
    spine = panel_mod.build_week_spine(
        con, history_start, history_end + timedelta(weeks=max(DEFAULT_HORIZONS))
    )
    panel = panel_mod.build_panel(raw, spine, store_attrs)
    panel = panel_mod.add_censoring_correction(panel)
    feat = panel_mod.add_features(panel, history_start)
    return baseline.add_naive_forecast(feat)


def run_backtest(
    feat: pl.DataFrame,
    horizons: range = DEFAULT_HORIZONS,
    origins: tuple[int, ...] = ORIGINS,
    log=print,
) -> pl.DataFrame:
    all_results: list[pl.DataFrame] = []
    for i, origin in enumerate(origins):
        t0 = time.time()

        for h in horizons:
            # One exact-calendar-week join (lgbm.build_horizon_dataset) per
            # horizon, reused for both models -- naive and LightGBM must be
            # scored against the exact same actuals, and building this
            # dataset twice (once per model) would be wasted work at this
            # panel's scale.
            ds = lgbm.build_horizon_dataset(feat, h)
            origin_ds = ds.filter(pl.col("week_index") == origin).filter(
                pl.col("target").is_not_null()
            )

            all_results.append(
                origin_ds.select(
                    pl.lit("naive").alias("model"),
                    pl.col("target_is_promo_week").alias("is_promo_week"),
                    pl.lit(h).alias("horizon"),
                    pl.col("target").alias("actual"),
                    pl.col("naive_forecast").alias("forecast"),
                )
            )

            train = ds.filter((pl.col("week_index") + h <= origin) & pl.col("target").is_not_null())
            model = lgbm.train_point_model(train)
            forecast = lgbm.predict(model, origin_ds)
            all_results.append(
                origin_ds.select(
                    pl.lit("lightgbm").alias("model"),
                    pl.col("target_is_promo_week").alias("is_promo_week"),
                    pl.lit(h).alias("horizon"),
                    pl.col("target").alias("actual"),
                ).with_columns(pl.Series("forecast", forecast))
            )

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
