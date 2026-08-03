"""Runs the full rolling-origin backtest against the built `dev`-scale
warehouse and writes results/summary to outputs/. Standalone script:

    uv run python projects/EATP-017/src/run_backtest.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = PROJECT_DIR.parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(PROJECT_DIR))

from bramvel_platform.lib.db import get_duckdb_connection  # noqa: E402
from bramvel_platform.lib.parameters import HISTORY_END, HISTORY_START  # noqa: E402
from src.backtest.metrics import summarize  # noqa: E402
from src.backtest.rolling_origin import build_backtest_panel, run_backtest  # noqa: E402

OUTPUT_DIR = PROJECT_DIR / "outputs"


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    con = get_duckdb_connection(read_only=True)
    t0 = time.time()
    log("Building feature panel...")
    feat = build_backtest_panel(con, HISTORY_START, HISTORY_END)
    con.close()
    log(f"Panel built: {feat.shape} in {time.time() - t0:.1f}s")
    feat.write_parquet(OUTPUT_DIR / "feature_panel.parquet")

    t0 = time.time()
    results = run_backtest(feat, log=log)
    log(f"Backtest complete: {results.shape} in {time.time() - t0:.1f}s")
    results.write_parquet(OUTPUT_DIR / "backtest_results.parquet")

    summary = summarize(results)
    summary.write_parquet(OUTPUT_DIR / "backtest_summary.parquet")
    summary.write_csv(OUTPUT_DIR / "backtest_summary.csv")

    overall = summary.filter((summary["is_promo_week"] == "ALL") & (summary["horizon"] == 0))
    log("Overall WAPE/MAPE by model:")
    log(str(overall))

    by_promo = summary.filter((summary["is_promo_week"] != "ALL") & (summary["horizon"] == 0))
    log("WAPE/MAPE by promo/non-promo week:")
    log(str(by_promo))


if __name__ == "__main__":
    main()
