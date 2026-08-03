"""Fits quantile (10%/90%) LightGBM models at the last backtest origin and
checks whether ~80% of held-out actuals fall inside the resulting 80%
prediction interval -- the charter's calibration acceptance criterion.

Scoped to one origin (week_index=234, the same last origin the point-
forecast backtest used), not all three: this triples the LightGBM fits per
horizon (point + 2 quantile), and one origin's evaluation rows per horizon
(tens of thousands, see README.md) is already a large enough sample to
check calibration honestly without tripling the whole backtest's runtime.

    uv run python projects/EATP-017/src/check_calibration.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = PROJECT_DIR.parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(PROJECT_DIR))

import numpy as np  # noqa: E402
import polars as pl  # noqa: E402

from bramvel_platform.lib.db import get_duckdb_connection  # noqa: E402
from bramvel_platform.lib.parameters import HISTORY_END, HISTORY_START  # noqa: E402
from src.backtest.metrics import coverage_rate  # noqa: E402
from src.backtest.rolling_origin import ORIGINS, build_backtest_panel  # noqa: E402
from src.models import lgbm  # noqa: E402

OUTPUT_DIR = PROJECT_DIR / "outputs"
ORIGIN = ORIGINS[-1]
ALPHA = 0.2
HORIZONS = range(1, 5)


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def main() -> None:
    con = get_duckdb_connection(read_only=True)
    feat = build_backtest_panel(con, HISTORY_START, HISTORY_END)
    con.close()

    rows = []
    all_actual, all_lo, all_hi = [], [], []
    for h in HORIZONS:
        ds = lgbm.build_horizon_dataset(feat, h)
        train = ds.filter((pl.col("week_index") + h <= ORIGIN) & pl.col("target").is_not_null())
        predict_rows = ds.filter(pl.col("week_index") == ORIGIN).filter(
            pl.col("target").is_not_null()
        )

        lo_model = lgbm.train_quantile_model(train, ALPHA / 2)
        hi_model = lgbm.train_quantile_model(train, 1 - ALPHA / 2)
        lo = lgbm.predict(lo_model, predict_rows)
        hi = np.maximum(lgbm.predict(hi_model, predict_rows), lo)
        actual = predict_rows["target"].to_numpy()

        cov = coverage_rate(actual, lo, hi)
        rows.append({"horizon": h, "coverage_rate": cov, "n": len(actual)})
        all_actual.append(actual)
        all_lo.append(lo)
        all_hi.append(hi)
        log(f"horizon {h}: coverage={cov:.3f} n={len(actual)}")

    overall_cov = coverage_rate(
        np.concatenate(all_actual), np.concatenate(all_lo), np.concatenate(all_hi)
    )
    rows.append(
        {"horizon": "ALL", "coverage_rate": overall_cov, "n": sum(len(a) for a in all_actual)}
    )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(rows).write_csv(OUTPUT_DIR / "calibration.csv")
    log(f"Overall coverage at origin={ORIGIN}: {overall_cov:.3f}")


if __name__ == "__main__":
    main()
