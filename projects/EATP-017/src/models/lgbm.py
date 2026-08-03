"""Pooled global LightGBM demand model.

One model per horizon, every (product_id, store_key) series pooled into a
single training set -- the only tractable approach at this project's
cardinality (3.47M series; EATP-016's per-series Holt-Winters alternative
would mean 3.47M individual model fits). Categorical features are the
product/store *attributes* (category, subcategory, brand, private label,
store format, country) rather than product_id/store_key themselves --
exactly the "new product demand via attribute similarity" the charter asks
for: a brand-new SKU with zero prior observations has every lag/rolling
feature null (LightGBM's native missing-value handling routes it down a
learned default branch) but still gets a real prediction from its
attributes and its (category, store_format) cold-start fallback level.
"""

from __future__ import annotations

import lightgbm as lgb
import numpy as np
import polars as pl

from ..features.panel import GROUP, target_week_calendar

NUMERIC_FEATURE_COLS = [
    "week_index",
    "month",
    "is_december",
    "is_august",
    "week_sin",
    "week_cos",
    "lag_1",
    "rolling_mean_4",
    "weeks_since_prev_obs",
    "promo_intensity_trailing4",
    "censoring_rate_trailing13",
    "price_index_vs_category",
    "is_private_label",
    "own_trailing_median_demand",
    "category_store_trailing_median_demand",
    "target_month",
    "target_is_december",
    "target_is_august",
    "target_week_sin",
    "target_week_cos",
]
CATEGORICAL_FEATURE_COLS = [
    "category",
    "subcategory_id",
    "brand_name",
    "store_format",
    "country_code",
]
FEATURE_COLS = NUMERIC_FEATURE_COLS + CATEGORICAL_FEATURE_COLS

_LGBM_PARAMS = {
    "n_estimators": 300,
    "learning_rate": 0.05,
    "num_leaves": 63,
    "min_child_samples": 100,
    "subsample": 0.8,
    "colsample_bytree": 0.8,
    "verbosity": -1,
}


def build_horizon_dataset(feat: pl.DataFrame, horizon: int) -> pl.DataFrame:
    """One row per (product_id, store_key, origin week): features known at
    the origin plus the target week's calendar features, and the horizon's
    target value (null when there is no snapshot for that series at
    exactly origin + horizon calendar weeks -- the true forecast frontier,
    or simply a week that series has no activity in).

    Deliberately an exact-week self-join on `week_index`, not
    `.shift(-horizon).over(group)`: this panel is sparse (only weeks with a
    snapshot are rows at all -- see features/panel.py's module docstring),
    so "the row `horizon` positions ahead in this series' own sequence" is
    "the row `horizon` *observations* ahead", not "`horizon` *calendar*
    weeks ahead" -- wrong for a fixed-horizon forecast target, and would
    silently shrink the usable training set by an order of magnitude at
    horizon 2+ as most series simply don't have that many observations at
    all (caught during this project's own build -- see README.md).
    """
    group = list(GROUP)
    df = feat.with_columns(list(target_week_calendar(pl.col("week_start_date"), horizon).values()))
    df = df.with_columns((pl.col("week_index") + horizon).alias("_target_week_index"))

    future = feat.select(
        *group,
        pl.col("week_index").alias("_target_week_index"),
        pl.col("corrected_demand").alias("target"),
        # The target *week's own* promo flag -- needed to report accuracy
        # separately for promoted vs. non-promoted weeks (this project's
        # acceptance criteria), never as a model feature (the origin can't
        # know in advance whether a future week will be promotional; see
        # features/panel.py's module docstring on trailing-only promo
        # signals for the same reasoning EATP-016 applied).
        pl.col("is_promo_week").alias("target_is_promo_week"),
    )
    return df.join(future, on=[*group, "_target_week_index"], how="left").drop("_target_week_index")


def _to_xy(df: pl.DataFrame) -> tuple[object, np.ndarray | None]:
    x = df.select(FEATURE_COLS).to_pandas()
    for c in CATEGORICAL_FEATURE_COLS:
        x[c] = x[c].astype("category")
    y = df["target"].to_numpy() if "target" in df.columns else None
    return x, y


def train_point_model(train_df: pl.DataFrame) -> lgb.LGBMRegressor:
    x, y = _to_xy(train_df)
    model = lgb.LGBMRegressor(objective="regression_l1", **_LGBM_PARAMS)
    model.fit(x, y, categorical_feature=CATEGORICAL_FEATURE_COLS)
    return model


def train_quantile_model(train_df: pl.DataFrame, alpha: float) -> lgb.LGBMRegressor:
    x, y = _to_xy(train_df)
    model = lgb.LGBMRegressor(objective="quantile", alpha=alpha, **_LGBM_PARAMS)
    model.fit(x, y, categorical_feature=CATEGORICAL_FEATURE_COLS)
    return model


def predict(model: lgb.LGBMRegressor, predict_df: pl.DataFrame) -> np.ndarray:
    x, _ = _to_xy(predict_df)
    return np.clip(model.predict(x), a_min=0, a_max=None)
