"""LightGBM direct multi-horizon forecaster.

One global model per horizon (not per series): all 46 series across the
three volume streams (store transactions, warehouse throughput, service
cases) are pooled into a single training set, with `series_type_idx`/
`series_key_idx`/`series_attr_idx` as native categorical features -- same
"one pooled model, categoricals carry series identity" design as
EATP-016/017/020, extended here to a *heterogeneous* pool (three different
fact tables, one shared feature schema) rather than one homogeneous panel.
"Direct" strategy -- a separate model per horizon 1..42 -- rather than
recursive multi-step, so a horizon-1 error can never compound into
horizon-42 (same reasoning as EATP-016's `docs/catalogs/kpi-catalog.md`
accuracy-by-horizon requirement).

Training-row leakage guard: a row (origin day t, horizon h) is only used to
train the horizon-h model if its *target* day (t + h) is at or before the
backtest origin cutoff.
"""

from __future__ import annotations

import lightgbm as lgb
import numpy as np
import polars as pl

from ..features.panel import GROUP, add_target_day_calendar

FEATURE_COLS = [
    "day_index",
    "day_of_week_iso",
    "month",
    "is_weekend",
    "is_december",
    "is_august",
    "is_holiday",
    "dow_sin",
    "dow_cos",
    "month_sin",
    "month_cos",
    "lag_1",
    "lag_7",
    "lag_14",
    "lag_28",
    "lag_42",
    "lag_365",
    "rolling_mean_7",
    "rolling_mean_28",
    "target_dow",
    "target_month",
    "target_is_weekend",
    "target_is_december",
    "target_is_august",
    "target_is_holiday",
    "target_dow_sin",
    "target_dow_cos",
    "target_month_sin",
    "target_month_cos",
    "series_type_idx",
    "series_key_idx",
    "series_attr_idx",
]
CATEGORICAL_COLS = ["series_type_idx", "series_key_idx", "series_attr_idx"]

_LGBM_PARAMS = {
    "n_estimators": 300,
    "learning_rate": 0.05,
    "num_leaves": 63,
    "min_child_samples": 30,
    "subsample": 0.8,
    "colsample_bytree": 0.8,
    "verbosity": -1,
}


def build_index_maps(
    feat: pl.DataFrame,
) -> tuple[dict[str, int], dict[str, int], dict[str, int]]:
    """series_type/series_key/series_attr -> small dense integer codes
    LightGBM treats as categorical. series_attr is null for service_case
    rows -- `replace_strict(default=None)` at use time leaves those as a
    missing category, which pandas' `category` dtype and LightGBM both
    handle natively.
    """
    types = feat.select("series_type").unique().sort("series_type").to_series().to_list()
    keys = feat.select("series_key").unique().sort("series_key").to_series().to_list()
    attrs = (
        feat.select("series_attr").drop_nulls().unique().sort("series_attr").to_series().to_list()
    )
    return (
        {v: i for i, v in enumerate(types)},
        {v: i for i, v in enumerate(keys)},
        {v: i for i, v in enumerate(attrs)},
    )


def build_horizon_dataset(
    feat: pl.DataFrame,
    horizon: int,
    type_idx: dict[str, int],
    key_idx: dict[str, int],
    attr_idx: dict[str, int],
) -> pl.DataFrame:
    """One row per (series, origin day): features known at the origin plus
    the target day's calendar/holiday features, and the horizon's target
    value (null at the true forecast frontier, where it doesn't exist yet).
    """
    df = feat.with_columns(
        pl.col("series_type").replace_strict(type_idx, default=None).alias("series_type_idx"),
        pl.col("series_key").replace_strict(key_idx, default=None).alias("series_key_idx"),
        pl.col("series_attr").replace_strict(attr_idx, default=None).alias("series_attr_idx"),
    )
    df = add_target_day_calendar(df, horizon)
    df = df.with_columns(pl.col("volume").shift(-horizon).over(list(GROUP)).alias("target"))
    return df


def _to_xy(df: pl.DataFrame) -> tuple[object, np.ndarray | None]:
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
    origin_day_index: int,
    horizon: int,
    type_idx: dict[str, int],
    key_idx: dict[str, int],
    attr_idx: dict[str, int],
) -> pl.DataFrame:
    """Train the horizon-h model on data available at `origin_day_index` and
    predict for every series at that origin. Returns series_type,
    series_key, calendar_date, forecast.
    """
    ds = build_horizon_dataset(feat, horizon, type_idx, key_idx, attr_idx)
    train = ds.filter(
        (pl.col("day_index") + horizon <= origin_day_index) & pl.col("target").is_not_null()
    )
    predict_rows = ds.filter(pl.col("day_index") == origin_day_index)
    model = train_point_model(train)
    forecast = predict(model, predict_rows)
    return predict_rows.select("series_type", "series_key", "calendar_date").with_columns(
        pl.Series("forecast", forecast)
    )
