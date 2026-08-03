"""Measures promotional uplift by category from the corrected-demand panel
and compares it against the generator's documented 1.4x-3.2x range
(docs/engineering/synthetic-data.md) -- the acceptance criterion this
project's own generator fix
(bramvel_platform/source_systems/entities/sales_transaction.py's
`_PROMO_UPLIFT_BY_CATEGORY`) was built to satisfy. Uses the full history
(not scoped to a single backtest origin): this is a historical measurement
of an already-realised pattern, not a forecast evaluation.

    uv run python projects/EATP-017/src/analyze_promo_uplift.py
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = PROJECT_DIR.parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(PROJECT_DIR))

import numpy as np  # noqa: E402
import polars as pl  # noqa: E402

from bramvel_platform.lib import parameters  # noqa: E402
from bramvel_platform.lib.db import get_duckdb_connection  # noqa: E402
from bramvel_platform.lib.parameters import HISTORY_END, HISTORY_START  # noqa: E402
from src.backtest.rolling_origin import build_backtest_panel  # noqa: E402

OUTPUT_DIR = PROJECT_DIR / "outputs"

# Mirrors sales_transaction.py's _PROMO_UPLIFT_BY_CATEGORY exactly -- the
# generator's own reference values, not re-derived or guessed here.
_DOCUMENTED_UPLIFT_BY_CATEGORY = dict(
    zip(parameters.CATEGORIES, np.linspace(1.4, 3.2, len(parameters.CATEGORIES)), strict=True)
)


def main() -> None:
    con = get_duckdb_connection(read_only=True)
    feat = build_backtest_panel(con, HISTORY_START, HISTORY_END)
    con.close()

    grp = feat.group_by(["category", "is_promo_week"]).agg(
        pl.col("corrected_demand").mean().alias("mean_demand"), pl.len().alias("n")
    )
    promo = (
        grp.filter(pl.col("is_promo_week"))
        .rename({"mean_demand": "mean_demand_promo", "n": "n_promo"})
        .drop("is_promo_week")
    )
    nonpromo = (
        grp.filter(~pl.col("is_promo_week"))
        .rename({"mean_demand": "mean_demand_nonpromo", "n": "n_nonpromo"})
        .drop("is_promo_week")
    )

    result = (
        promo.join(nonpromo, on="category")
        .with_columns(
            (pl.col("mean_demand_promo") / pl.col("mean_demand_nonpromo")).alias(
                "measured_uplift_x"
            )
        )
        .with_columns(
            pl.col("category")
            .replace_strict(_DOCUMENTED_UPLIFT_BY_CATEGORY, default=None)
            .alias("documented_uplift_x")
        )
        .with_columns(
            # The acceptance criterion is "lands in the 1.4x-3.2x generator
            # range" -- the documented range as a whole, not a tolerance
            # band around each category's own specific assigned multiplier.
            ((pl.col("measured_uplift_x") >= 1.4) & (pl.col("measured_uplift_x") <= 3.2)).alias(
                "lands_in_range"
            )
        )
        .sort("category")
    )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    result.write_csv(OUTPUT_DIR / "promo_uplift_by_category.csv")
    print(result)


if __name__ == "__main__":
    main()
