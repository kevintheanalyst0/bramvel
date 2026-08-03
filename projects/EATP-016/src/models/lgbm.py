"""LightGBM direct multi-horizon forecaster.

One global model per horizon (not per store-category series): all
store-category series are pooled into a single training set, with
`store_idx`/`category_idx` as native categorical features. "Direct"
strategy -- a separate model per horizon 1..13 -- rather than recursive
multi-step, so a horizon-1 prediction error can never compound into the
horizon-13 input (docs/catalogs/kpi-catalog.md's accuracy-by-horizon
requirement would otherwise conflate model error with error propagation).

Training-row leakage guard: a row (origin week t, horizon h) is only used
to train the horizon-h model if its *target* week (t + h) is at or before
the backtest origin cutoff -- filtering on the row's own week_index alone
would let a late row's future target leak past the cutoff.
"""

from __future__ import annotations

import lightgbm as lgb
import numpy as np
import polars as pl

from ..features.panel import GROUP, target_week_calendar

FEATURE_COLS = [
    "week_index",
    "month",
    "is_december",
    "is_august",
    "week_sin",
    "week_cos",
    "lag_1",
    "lag_2",
    "lag_4",
    "lag_13",
    "lag_52",
    "rolling_mean_4",
    "rolling_mean_13",
    "promo_intensity_trailing4",
    "price_index_lag1",
    "target_month",
    "target_is_december",
    "target_is_august",
    "target_week_sin",
    "target_week_cos",
    "store_idx",
    "category_idx",
]
CATEGORICAL_COLS = ["store_idx", "category_idx"]
_CATEGORICAL_IDX = [FEATURE_COLS.index(c) for c in CATEGORICAL_COLS]

_LGBM_PARAMS = {
    "n_estimators": 300,
    "learning_rate": 0.05,
    "num_leaves": 63,
    "min_child_samples": 50,
    "subsample": 0.8,
    "colsample_bytree": 0.8,
    "verbosity": -1,
}


def build_index_maps(feat: pl.DataFrame) -> tuple[dict[int, int], dict[str, int]]:
    """store_key/category -> small dense integer codes LightGBM treats as categorical."""
    stores = feat.select("store_key").unique().sort("store_key").to_series().to_list()
    categories = feat.select("category").unique().sort("category").to_series().to_list()
    return {s: i for i, s in enumerate(stores)}, {c: i for i, c in enumerate(categories)}


def build_horizon_dataset(
    feat: pl.DataFrame,
    horizon: int,
    store_idx: dict[int, int],
    category_idx: dict[str, int],
) -> pl.DataFrame:
    """One row per (store, category, origin week): features known at the
    origin plus the target week's calendar features, and the horizon's
    target value (null at the true forecast frontier, where it doesn't
    exist yet).
    """
    df = feat.with_columns(
        pl.col("store_key").replace_strict(store_idx, default=None).alias("store_idx"),
        pl.col("category").replace_strict(category_idx, default=None).alias("category_idx"),
    )
    df = df.with_columns(list(target_week_calendar(pl.col("week_start_date"), horizon).values()))
    df = df.with_columns(
        pl.col("net_sales_amount_eur").shift(-horizon).over(list(GROUP)).alias("target")
    )
    return df


def _to_xy(df: pl.DataFrame) -> tuple[np.ndarray, np.ndarray | None]:
    x = df.select(FEATURE_COLS).to_pandas()
    for c in CATEGORICAL_COLS:
        x[c] = x[c].astype("category")
    y = df["target"].to_numpy() if "target" in df.columns else None
    return x, y


def train_point_model(train_df: pl.DataFrame) -> lgb.LGBMRegressor:
    x, y = _to_xy(train_df)
    model = lgb.LGBMRegressor(objective="regression_l1", **_LGBM_PARAMS)
    model.fit(x, y, categorical_feature=CATEGORICAL_COLS)
    return model


def train_quantile_model(train_df: pl.DataFrame, alpha: float) -> lgb.LGBMRegressor:
    x, y = _to_xy(train_df)
    model = lgb.LGBMRegressor(objective="quantile", alpha=alpha, **_LGBM_PARAMS)
    model.fit(x, y, categorical_feature=CATEGORICAL_COLS)
    return model


def predict(model: lgb.LGBMRegressor, predict_df: pl.DataFrame) -> np.ndarray:
    x, _ = _to_xy(predict_df)
    return np.clip(model.predict(x), a_min=0, a_max=None)


def backtest_forecast(
    feat: pl.DataFrame,
    origin_week_index: int,
    horizon: int,
    store_idx: dict[int, int],
    category_idx: dict[str, int],
) -> pl.DataFrame:
    """Train the horizon-h model on data available at `origin_week_index`
    and predict for every series at that origin. Returns store_key,
    category, week_start_date, forecast.
    """
    ds = build_horizon_dataset(feat, horizon, store_idx, category_idx)
    train = ds.filter(
        (pl.col("week_index") + horizon <= origin_week_index) & pl.col("target").is_not_null()
    )
    predict_rows = ds.filter(pl.col("week_index") == origin_week_index)
    model = train_point_model(train)
    forecast = predict(model, predict_rows)
    return predict_rows.select("store_key", "category", "week_start_date").with_columns(
        pl.Series("forecast", forecast)
    )
