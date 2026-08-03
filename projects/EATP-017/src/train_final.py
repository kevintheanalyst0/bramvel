"""Trains the pooled LightGBM demand model on the full history and writes
the 4-week-ahead forecast to outputs/forecast_output.parquet -- the source
bramvel_platform/transform/models/marts/forecast/demand_sku_location_week.sql
reads via read_parquet.

    uv run python projects/EATP-017/src/train_final.py
"""

from __future__ import annotations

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
from src.backtest.rolling_origin import build_backtest_panel  # noqa: E402
from src.models import lgbm  # noqa: E402

OUTPUT_DIR = PROJECT_DIR / "outputs"
HORIZON = 4
CI_ALPHA = 0.2  # 80% interval, same convention as EATP-016


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def main() -> None:
    con = get_duckdb_connection(read_only=True)
    log("Building full panel (history + forecast horizon spine)...")
    feat = build_backtest_panel(con, HISTORY_START, HISTORY_END)
    con.close()
    last_week_index = feat.filter(pl.col("week_start_date") <= HISTORY_END)["week_index"].max()
    log(f"Training on history through week_index={last_week_index} ({HISTORY_END})")

    frames = []
    for h in range(1, HORIZON + 1):
        ds = lgbm.build_horizon_dataset(feat, h)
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
        lo = np.minimum(lo, point)
        hi = np.maximum(hi, point)

        target_date = predict_rows["week_start_date"][0] + timedelta(weeks=h)
        frames.append(
            predict_rows.select("product_id", "store_key").with_columns(
                pl.lit(target_date).alias("week_start_date"),
                pl.lit(h).alias("horizon_weeks"),
                pl.Series("forecast_demand_units", point),
                pl.Series("forecast_lower_units", lo),
                pl.Series("forecast_upper_units", hi),
            )
        )
        log(f"lightgbm horizon {h}/{HORIZON} trained ({len(train)} training rows)")

    out = pl.concat(frames).with_columns(
        pl.lit("lightgbm").alias("model_name"), pl.lit(datetime.now(UTC)).alias("generated_at")
    )
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out.write_parquet(OUTPUT_DIR / "forecast_output.parquet")
    log(f"Wrote {out.shape[0]} rows to {OUTPUT_DIR / 'forecast_output.parquet'}")


if __name__ == "__main__":
    main()
