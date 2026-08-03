"""Trains the winning model (by backtest WAPE, see outputs/backtest_summary.csv
and README.md) on the full history through docs/business/parameters.md's
HISTORY_END and writes the 13-week-ahead forecast to
outputs/forecast_output.parquet -- the source
bramvel_platform/transform/models/marts/forecast/
forecast_sales_weekly_by_store_category.sql reads via read_parquet.

    uv run python projects/EATP-016/src/train_final.py lightgbm
    uv run python projects/EATP-016/src/train_final.py holt_winters
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = PROJECT_DIR.parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(PROJECT_DIR))

import numpy as np  # noqa: E402
import polars as pl  # noqa: E402

from bramvel_platform.lib.db import get_duckdb_connection  # noqa: E402
from bramvel_platform.lib.parameters import HISTORY_END, HISTORY_START  # noqa: E402
from src.features import panel as panel_mod  # noqa: E402
from src.models import ets, lgbm  # noqa: E402

OUTPUT_DIR = PROJECT_DIR / "outputs"
HORIZON = 13
CI_ALPHA = 0.2  # 80% interval -- matches ets.final_forecast_with_ci's default


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def build_full_panel(con) -> pl.DataFrame:
    forecast_end = HISTORY_END + timedelta(weeks=HORIZON)
    raw = panel_mod.fetch_raw_weekly(con)
    spine = panel_mod.build_week_spine(con, HISTORY_START, forecast_end)
    grid = panel_mod.build_full_grid(raw, spine)
    return panel_mod.add_features(grid, HISTORY_START)


def train_lightgbm_final(
    feat: pl.DataFrame,
    store_idx: dict[int, int],
    category_idx: dict[str, int],
    last_week_index: int,
) -> pl.DataFrame:
    frames = []
    for h in range(1, HORIZON + 1):
        ds = lgbm.build_horizon_dataset(feat, h, store_idx, category_idx)
        train = ds.filter(
            (pl.col("week_index") + h <= last_week_index) & pl.col("target").is_not_null()
        )
        predict_rows = ds.filter(pl.col("week_index") == last_week_index)

        point_model = lgbm.train_point_model(train)
        lo_model = lgbm.train_quantile_model(train, CI_ALPHA / 2)
        hi_model = lgbm.train_quantile_model(train, 1 - CI_ALPHA / 2)

        point = lgbm.predict(point_model, predict_rows)
        lo = lgbm.predict(lo_model, predict_rows)
        hi = lgbm.predict(hi_model, predict_rows)
        # Quantile models are trained independently of the point model and
        # of each other -- nothing stops a quantile crossing in practice.
        # Clip so the reported band always contains the point forecast.
        lo = np.minimum(lo, point)
        hi = np.maximum(hi, point)

        target_date = predict_rows["week_start_date"][0] + timedelta(weeks=h)
        frames.append(
            predict_rows.select("store_key", "category").with_columns(
                pl.lit(target_date).alias("week_start_date"),
                pl.lit(h).alias("horizon_weeks"),
                pl.Series("forecast_net_sales_amount_eur", point),
                pl.Series("forecast_lower_eur", lo),
                pl.Series("forecast_upper_eur", hi),
            )
        )
        log(f"lightgbm horizon {h}/{HORIZON} trained ({len(train)} training rows)")
    return pl.concat(frames)


def train_ets_final(feat: pl.DataFrame) -> pl.DataFrame:
    result = ets.final_forecast_with_ci(feat, HORIZON, alpha=CI_ALPHA)
    last_week_start = feat["week_start_date"].max()
    result = result.with_columns(
        (pl.lit(last_week_start) + pl.duration(days=pl.col("horizon") * 7)).alias("week_start_date")
    )
    return result.select(
        "store_key",
        "category",
        "week_start_date",
        pl.col("horizon").alias("horizon_weeks"),
        pl.col("forecast").alias("forecast_net_sales_amount_eur"),
        pl.col("forecast_lower").alias("forecast_lower_eur"),
        pl.col("forecast_upper").alias("forecast_upper_eur"),
    )


def main(model_name: str) -> None:
    con = get_duckdb_connection(read_only=True)
    log("Building full panel (history + forecast horizon spine)...")
    feat = build_full_panel(con)
    con.close()
    last_week_index = feat.filter(pl.col("week_start_date") <= HISTORY_END)["week_index"].max()
    log(f"Training on history through week_index={last_week_index} ({HISTORY_END})")

    if model_name == "lightgbm":
        store_idx, category_idx = lgbm.build_index_maps(feat)
        out = train_lightgbm_final(feat, store_idx, category_idx, last_week_index)
    elif model_name == "holt_winters":
        history = feat.filter(pl.col("week_index") <= last_week_index)
        out = train_ets_final(history)
    else:
        raise ValueError(
            f"Unknown model_name {model_name!r}. Expected 'lightgbm' or 'holt_winters'."
        )

    out = out.with_columns(
        pl.lit(model_name).alias("model_name"), pl.lit(datetime.now(UTC)).alias("generated_at")
    )
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out.write_parquet(OUTPUT_DIR / "forecast_output.parquet")
    log(f"Wrote {out.shape[0]} rows to {OUTPUT_DIR / 'forecast_output.parquet'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model_name", choices=["lightgbm", "holt_winters"])
    args = parser.parse_args()
    main(args.model_name)
