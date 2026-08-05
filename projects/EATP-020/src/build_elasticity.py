"""Builds category and key-SKU price elasticity, and the margin-impact
simulation, writing:

    outputs/elasticity_by_category.parquet
    outputs/elasticity_by_sku.parquet
    outputs/margin_simulation.parquet
    outputs/margin_opportunity.parquet

    uv run python projects/EATP-020/src/build_elasticity.py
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
from bramvel_platform.lib.parameters import HISTORY_END  # noqa: E402
from src.elasticity import model, panel, simulate  # noqa: E402

OUTPUT_DIR = PROJECT_DIR / "outputs"


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def build() -> None:
    con = get_duckdb_connection(read_only=True)

    log("Fetching category-day panel...")
    category_panel = panel.add_category_day_features(panel.fetch_category_day_panel(con))
    log(
        f"{category_panel.height} category-day rows, {category_panel['category'].n_unique()} categories."
    )

    log("Fitting category-level log-log elasticity...")
    category_elasticity = model.estimate_category_elasticity(category_panel)
    log(
        f"{(category_elasticity['beta_price'] < 0).sum()}/{category_elasticity.height} "
        "categories have a negative point estimate."
    )

    log("Selecting key SKUs (top revenue, enough history and price variation)...")
    sku_candidates = panel.fetch_key_sku_candidates(con)
    log(f"{sku_candidates.height} key SKUs selected across categories.")
    sku_month_panel = panel.add_sku_month_features(
        panel.fetch_sku_month_panel(con, sku_candidates["product_key"].to_list())
    )

    log("Fitting SKU-level log-log elasticity...")
    sku_elasticity = model.estimate_sku_elasticity(sku_month_panel, sku_candidates)
    log(f"{sku_elasticity.height} key-SKU elasticity estimates.")

    log("Fetching category baseline (price, quantity, cost) for margin simulation...")
    baseline = simulate.fetch_category_baseline(con, HISTORY_END.year)
    con.close()

    log("Simulating margin-impact curve...")
    curve = simulate.simulate_margin_curve(baseline, category_elasticity)
    opportunity = simulate.summarize_margin_opportunity(curve)
    log(f"{curve['category'].n_unique() if not curve.is_empty() else 0} categories simulated.")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    category_elasticity.write_parquet(OUTPUT_DIR / "elasticity_by_category.parquet")
    sku_elasticity.write_parquet(OUTPUT_DIR / "elasticity_by_sku.parquet")
    curve.write_parquet(OUTPUT_DIR / "margin_simulation.parquet")
    opportunity.write_parquet(OUTPUT_DIR / "margin_opportunity.parquet")
    log(f"Wrote outputs to {OUTPUT_DIR}")


if __name__ == "__main__":
    build()
