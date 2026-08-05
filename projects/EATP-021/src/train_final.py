"""Trains LightGBM (the winning model on WAPE -- see outputs/backtest_summary.csv
and README.md) on the full history through docs/business/parameters.md's
HISTORY_END and writes the 42-day-ahead forecast to
outputs/forecast_output.parquet -- the source
bramvel_platform/transform/models/marts/operations/volume_forecast.sql reads
via read_parquet.

    uv run python projects/EATP-021/src/train_final.py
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
from src.features import panel as panel_mod  # noqa: E402
from src.labour import labour_hours_required  # noqa: E402
from src.models import lgbm  # noqa: E402

OUTPUT_DIR = PROJECT_DIR / "outputs"
HORIZON = 42
CI_ALPHA = 0.2  # 80% interval
MODEL_NAME = "lightgbm"


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def build_full_panel(con) -> pl.DataFrame:
    forecast_end = HISTORY_END + timedelta(days=HORIZON)
    raw = panel_mod.fetch_raw(con)
    spine = panel_mod.build_date_spine(con, HISTORY_START, forecast_end)
    grid = panel_mod.build_full_grid(raw, spine)
    return panel_mod.add_features(grid, HISTORY_START)


def train_lightgbm_final(
    feat: pl.DataFrame,
    type_idx: dict[str, int],
    key_idx: dict[str, int],
    attr_idx: dict[str, int],
    last_day_index: int,
) -> pl.DataFrame:
    frames = []
    for h in range(1, HORIZON + 1):
        ds = lgbm.build_horizon_dataset(feat, h, type_idx, key_idx, attr_idx)
        train = ds.filter(
            (pl.col("day_index") + h <= last_day_index) & pl.col("target").is_not_null()
        )
        predict_rows = ds.filter(pl.col("day_index") == last_day_index)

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

        target_date = predict_rows["calendar_date"][0] + timedelta(days=h)
        horizon_frame = predict_rows.select(
            "series_type", "series_key", "series_country", "series_attr"
        ).with_columns(
            pl.lit(target_date).alias("calendar_date"),
            pl.lit(h).alias("horizon_days"),
            pl.Series("forecast_volume", point),
            pl.Series("forecast_lower", lo),
            pl.Series("forecast_upper", hi),
        )
        horizon_frame = horizon_frame.with_columns(
            pl.struct(["forecast_volume", "series_type", "series_attr"])
            .map_elements(
                lambda r: labour_hours_required(
                    r["forecast_volume"], r["series_type"], r["series_attr"]
                ),
                return_dtype=pl.Float64,
            )
            .alias("forecast_labour_hours")
        )
        frames.append(horizon_frame)
        if h % 7 == 0 or h == HORIZON:
            log(f"lightgbm horizon {h}/{HORIZON} trained ({len(train)} training rows)")
    return pl.concat(frames)


def main() -> None:
    con = get_duckdb_connection(read_only=True)
    log("Building full panel (history + forecast horizon spine)...")
    feat = build_full_panel(con)
    con.close()
    last_day_index = feat.filter(pl.col("calendar_date") <= HISTORY_END)["day_index"].max()
    log(f"Training on history through day_index={last_day_index} ({HISTORY_END})")

    type_idx, key_idx, attr_idx = lgbm.build_index_maps(feat)
    out = train_lightgbm_final(feat, type_idx, key_idx, attr_idx, last_day_index)

    out = out.with_columns(
        pl.lit(MODEL_NAME).alias("model_name"), pl.lit(datetime.now(UTC)).alias("generated_at")
    )
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out.write_parquet(OUTPUT_DIR / "forecast_output.parquet")
    log(f"Wrote {out.shape[0]} rows to {OUTPUT_DIR / 'forecast_output.parquet'}")


if __name__ == "__main__":
    main()
