"""Weekly store-category net sales panel and leak-free feature engineering.

Grain: one row per store_key, category, ISO (year, week). Built from
core.fact_sales_line joined to dim_date and dim_product, restricted to
store_key > 0 (a real store -- store_key = -2 marks pure e-commerce lines,
which this project does not forecast, per docs/domains/sales.md's
click-and-collect note that a genuine store fulfilment is the only case
with a real store_key) and category is not null (excludes dim_product's
own -1/-2 special members).

"No feature uses information unavailable at forecast time"
(roadmap/charters/EATP-016.md's acceptance criteria) governs every function
here:
  - calendar features of the *target* week (month, ISO week,
    December/August flags) are always knowable in advance -- calendar
    arithmetic, not sales data -- so they are computed directly from the
    date, never read off a future row.
  - every sales-derived feature (lags, rolling means, promo intensity,
    price level) is shifted so the value attached to origin week t only
    uses actuals from week <= t. There is no forward promotion or price
    calendar in this warehouse (dim_promotion has no real rows yet, per
    docs/catalogs/conformed-dimensions.md) so promo/price features are
    trailing indicators of recent behaviour, not a known future plan.
"""

from __future__ import annotations

import math
from datetime import date

import polars as pl

WEEK_DAYS = 7
SEASONAL_PERIOD_WEEKS = 52
LAGS = (1, 2, 4, 13, 52)
ROLLING_WINDOWS = (4, 13)
GROUP = ("store_key", "category")

_RAW_QUERY = """
    select
        f.store_key,
        p.category,
        d.iso_year,
        d.iso_week,
        min(d.calendar_date) as week_start_date,
        sum(f.net_sales_amount_eur) as net_sales_amount_eur,
        sum(f.sold_quantity) as sold_quantity,
        sum(case when f.promotion_key = -1 then f.net_sales_amount_eur else 0 end)
            as promo_net_sales_amount_eur,
        count(*) filter (where f.promotion_key = -1) as promo_line_count,
        count(*) as line_count
    from core.fact_sales_line f
    inner join core.dim_date d on f.date_key = d.date_key
    inner join core.dim_product p on f.product_key = p.product_key
    where f.store_key > 0 and p.category is not null
    group by 1, 2, 3, 4
"""

_SPINE_QUERY = """
    select
        iso_year,
        iso_week,
        min(calendar_date) as week_start_date
    from core.dim_date
    where calendar_date between ? and ?
    group by 1, 2
    order by week_start_date
"""


def fetch_raw_weekly(con) -> pl.DataFrame:
    """One row per store_key, category, ISO (year, week) that actually had a sale."""
    return con.execute(_RAW_QUERY).pl()


def build_week_spine(con, start_date: date, end_date: date) -> pl.DataFrame:
    """Every ISO (year, week) between start_date and end_date, from dim_date's spine.

    dim_date is generated 2020-01-01..2029-12-31 (docs/architecture: Type 1,
    full calendar spine) so this covers both the training history and the
    forecast horizon with the same ISO week convention.
    """
    return con.execute(_SPINE_QUERY, [start_date, end_date]).pl()


def build_full_grid(raw: pl.DataFrame, week_spine: pl.DataFrame) -> pl.DataFrame:
    """Cross join every (store_key, category) that ever sold anything against
    every week in the spine, zero-filling weeks with no sales.

    A missing store-category-week is a real zero (nothing sold), not
    missing data -- silently dropping it would understate both the
    seasonal-naive baseline's lag-52 lookups and every accuracy metric.
    """
    stores_categories = raw.select("store_key", "category").unique()
    grid = stores_categories.join(week_spine, how="cross")
    value_cols = raw.drop("week_start_date")
    panel = grid.join(
        value_cols,
        on=["store_key", "category", "iso_year", "iso_week"],
        how="left",
    )
    fill_cols = [
        "net_sales_amount_eur",
        "sold_quantity",
        "promo_net_sales_amount_eur",
        "promo_line_count",
        "line_count",
    ]
    panel = panel.with_columns([pl.col(c).fill_null(0) for c in fill_cols])
    return panel.sort(["store_key", "category", "week_start_date"])


def add_features(panel: pl.DataFrame, history_start: date) -> pl.DataFrame:
    """Attach every leak-free feature used by the candidate models.

    `week_index` and the calendar flags describe the row's own (origin)
    week. Horizon-specific target-week calendar features are computed
    separately by `target_week_calendar`, by date arithmetic, so they are
    available even at the true forecast frontier where no future row
    exists in the panel at all.
    """
    df = panel.sort(["store_key", "category", "week_start_date"])
    group = list(GROUP)

    df = df.with_columns(
        ((pl.col("week_start_date") - history_start).dt.total_days() // WEEK_DAYS)
        .cast(pl.Int32)
        .alias("week_index"),
        pl.col("week_start_date").dt.month().alias("month"),
    )
    df = df.with_columns(
        (pl.col("month") == 12).alias("is_december"),
        (pl.col("month") == 8).alias("is_august"),
        (2 * math.pi * pl.col("iso_week") / SEASONAL_PERIOD_WEEKS).sin().alias("week_sin"),
        (2 * math.pi * pl.col("iso_week") / SEASONAL_PERIOD_WEEKS).cos().alias("week_cos"),
        (pl.col("net_sales_amount_eur") / pl.col("sold_quantity").replace(0, None)).alias(
            "unit_price_eur"
        ),
        (
            pl.col("promo_net_sales_amount_eur") / pl.col("net_sales_amount_eur").replace(0, None)
        ).alias("promo_share"),
    )

    df = df.with_columns(
        [pl.col("net_sales_amount_eur").shift(h).over(group).alias(f"lag_{h}") for h in LAGS]
    )
    df = df.with_columns(
        [
            pl.col("net_sales_amount_eur")
            .shift(1)
            .over(group)
            .rolling_mean(w)
            .alias(f"rolling_mean_{w}")
            for w in ROLLING_WINDOWS
        ]
    )

    # Trailing (lagged) promo/price signals only -- the current week's own
    # promo share and price are part of what is being forecast, not
    # available at forecast time for a future origin.
    df = df.with_columns(
        pl.col("promo_share")
        .shift(1)
        .over(group)
        .rolling_mean(4)
        .alias("promo_intensity_trailing4"),
        pl.col("unit_price_eur").shift(1).over(group).alias("unit_price_lag1"),
        pl.col("unit_price_eur")
        .shift(1)
        .over(group)
        .rolling_mean(13)
        .alias("unit_price_rolling13"),
    )
    df = df.with_columns(
        (pl.col("unit_price_lag1") / pl.col("unit_price_rolling13")).alias("price_index_lag1")
    )
    return df


def target_week_calendar(week_start_date: pl.Expr, horizon: int) -> dict[str, pl.Expr]:
    """Calendar features of the week `horizon` weeks after `week_start_date`.

    Pure date arithmetic -- always knowable in advance, so safe to use as a
    feature for any horizon, including at the true forecast frontier.
    """
    target_date = week_start_date + pl.duration(days=horizon * WEEK_DAYS)
    target_month = target_date.dt.month()
    target_iso_week = target_date.dt.week()
    return {
        "target_month": target_month.alias("target_month"),
        "target_is_december": (target_month == 12).alias("target_is_december"),
        "target_is_august": (target_month == 8).alias("target_is_august"),
        "target_week_sin": (2 * math.pi * target_iso_week / SEASONAL_PERIOD_WEEKS)
        .sin()
        .alias("target_week_sin"),
        "target_week_cos": (2 * math.pi * target_iso_week / SEASONAL_PERIOD_WEEKS)
        .cos()
        .alias("target_week_cos"),
    }
