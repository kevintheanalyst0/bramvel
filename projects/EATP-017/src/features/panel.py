"""SKU-store-week demand panel and censoring-corrected, leak-free features.

Grain: one row per product_id (stable natural key, not the Type-2
`product_key`, so a mid-history attribute change never fragments a SKU's
own series), store_key, ISO (year, week). Built from
`core.fact_inventory_snapshot` (store_key > 0 only), not a dense
cross-join grid: `docs/engineering/synthetic-data.md` documents that table
as already scoped to "(product, location) pairs with at least one movement
that week", and at 3.47M distinct (product, store) pairs a dense grid
across every week would run to the billions of rows -- infeasible, and
also the wrong universe (a SKU-store pair with no snapshot that week has
no active assortment signal to forecast against, not a silent zero the way
a whole category is at EATP-016's coarser grain).

Consequence: a series can have gaps (weeks with no snapshot at all, not
weeks with zero demand). Every "lag" and "rolling" feature below is
therefore "N most recent *observed* weeks", not strictly "N calendar weeks
ago" -- `weeks_since_prev_obs` carries the actual calendar gap so the model
can discount a stale lag itself, rather than this module pretending the gap
doesn't exist.

Censored demand: `fact_inventory_snapshot.on_hand_quantity = 0` at a week's
end-of-week snapshot (Sunday 23:59, docs/domains/inventory.md) flags that
week as likely stocked out for at least part of it, meaning observed
`sold_quantity` understates true demand. `add_censoring_correction` below
documents the exact correction.
"""

from __future__ import annotations

import math
from datetime import date

import polars as pl

WEEK_DAYS = 7
SEASONAL_PERIOD_WEEKS = 52
GROUP = ("product_id", "store_key")
OWN_MEDIAN_WINDOW = 13
FALLBACK_MEDIAN_WINDOW = 13

_RAW_QUERY = """
    with weekly_sales as (
        select
            f.product_key, f.store_key, d.iso_year, d.iso_week,
            sum(f.sold_quantity) as sold_quantity,
            count(*) filter (where f.promotion_key = -1) as promo_line_count,
            count(*) as line_count
        from core.fact_sales_line f
        inner join core.dim_date d on f.date_key = d.date_key
        where f.store_key > 0
        group by 1, 2, 3, 4
    ),
    snapshot as (
        select
            s.product_key, s.store_key, d.iso_year, d.iso_week, s.on_hand_quantity
        from core.fact_inventory_snapshot s
        inner join core.dim_date d on s.date_key = d.date_key
        where s.store_key > 0
    )
    select
        p.product_id,
        sn.store_key,
        sn.iso_year,
        sn.iso_week,
        sn.on_hand_quantity,
        coalesce(ws.sold_quantity, 0) as sold_quantity,
        coalesce(ws.promo_line_count, 0) as promo_line_count,
        coalesce(ws.line_count, 0) as line_count,
        p.category,
        p.subcategory_id,
        p.brand_name,
        p.is_private_label,
        p.base_price_eur
    from snapshot sn
    inner join core.dim_product p on sn.product_key = p.product_key
    left join weekly_sales ws
        on sn.product_key = ws.product_key and sn.store_key = ws.store_key
        and sn.iso_year = ws.iso_year and sn.iso_week = ws.iso_week
"""

_SPINE_QUERY = """
    select iso_year, iso_week, min(calendar_date) as week_start_date
    from core.dim_date
    where calendar_date between ? and ?
    group by 1, 2
    order by week_start_date
"""

_STORE_QUERY = """
    select store_key, store_format, country_code
    from core.dim_store
    where is_current and store_key > 0
"""


def fetch_raw_weekly(con) -> pl.DataFrame:
    """One row per product_id, store_key, ISO (year, week) present in
    `fact_inventory_snapshot` -- the active-assortment universe, joined to
    that week's observed sales (0 when nothing sold).
    """
    return con.execute(_RAW_QUERY).pl()


def fetch_store_attributes(con) -> pl.DataFrame:
    return con.execute(_STORE_QUERY).pl()


def build_week_spine(con, start_date: date, end_date: date) -> pl.DataFrame:
    """Every ISO (year, week) between start_date and end_date -- same
    dim_date-spine technique as EATP-016's panel.py, so week_start_date is
    always that week's real Monday, never a day inferred from activity.
    """
    return con.execute(_SPINE_QUERY, [start_date, end_date]).pl()


def build_panel(
    raw: pl.DataFrame, week_spine: pl.DataFrame, store_attrs: pl.DataFrame
) -> pl.DataFrame:
    panel = raw.join(week_spine, on=["iso_year", "iso_week"], how="inner")
    panel = panel.join(store_attrs, on="store_key", how="inner")
    return panel.sort(["product_id", "store_key", "week_start_date"])


def add_censoring_correction(panel: pl.DataFrame) -> pl.DataFrame:
    """Corrects observed `sold_quantity` for censored (stocked-out) weeks.

    Method (two-tier, both trailing/shifted so no future data leaks in):
      1. `is_censored` = on_hand_quantity == 0 at that week's snapshot.
      2. For a censored week, replace `sold_quantity` with the greater of
         the observed value and the series' *own* trailing median of its
         last `OWN_MEDIAN_WINDOW` non-censored observed weeks.
      3. If the series has no prior non-censored observation yet (a brand
         new listing, or chronically out of stock), fall back to the
         trailing median of the same (category, store_format) bucket
         instead -- coarser, but still a real trailing figure, not an
         invented one.

    This is a floor correction, not a physical stockout-duration model:
    the weekly end-of-week snapshot cannot say how many days within the
    week were actually out of stock, so the correction raises a likely-
    understated observation to a plausible level rather than computing an
    exact missed-demand quantity. Documented as a limitation in README.md.
    """
    group = list(GROUP)
    df = panel.with_columns((pl.col("on_hand_quantity") == 0).alias("is_censored"))

    df = df.with_columns(
        pl.when(~pl.col("is_censored"))
        .then(pl.col("sold_quantity"))
        .otherwise(None)
        .alias("_uncensored_qty")
    )
    df = df.with_columns(
        pl.col("_uncensored_qty")
        .shift(1)
        .over(group)
        .rolling_median(OWN_MEDIAN_WINDOW, min_samples=1)
        .alias("own_trailing_median_demand")
    )

    fallback_group = ["category", "store_format"]
    df = df.sort([*fallback_group, "week_start_date"])
    df = df.with_columns(
        pl.col("_uncensored_qty")
        .shift(1)
        .over(fallback_group)
        .rolling_median(FALLBACK_MEDIAN_WINDOW, min_samples=1)
        .alias("category_store_trailing_median_demand")
    )
    df = df.sort([*list(GROUP), "week_start_date"])

    # own_trailing_median_demand / category_store_trailing_median_demand are
    # kept (not dropped) -- besides feeding the correction below, they are
    # this project's cold-start fallback: the level a brand-new SKU-store
    # pair (no prior observation of its own) is predicted against, by
    # models/baseline.py and as a LightGBM feature in models/lgbm.py.
    corrected = (
        pl.when(~pl.col("is_censored"))
        .then(pl.col("sold_quantity"))
        .otherwise(
            pl.max_horizontal(
                pl.col("sold_quantity"),
                pl.coalesce(
                    pl.col("own_trailing_median_demand"),
                    pl.col("category_store_trailing_median_demand"),
                ).fill_null(pl.col("sold_quantity")),
            )
        )
        .alias("corrected_demand")
    )
    df = df.with_columns(corrected)
    return df.drop("_uncensored_qty")


def add_features(panel: pl.DataFrame, history_start: date) -> pl.DataFrame:
    """Attach every leak-free feature the demand model uses.

    Must run after `add_censoring_correction` -- lags and rolling means are
    built on `corrected_demand`, not raw `sold_quantity`, since the whole
    point of the correction is to forecast true demand, not censored sales.
    """
    group = list(GROUP)
    df = panel.sort([*group, "week_start_date"])

    df = df.with_columns(
        ((pl.col("week_start_date") - history_start).dt.total_days() // WEEK_DAYS)
        .cast(pl.Int32)
        .alias("week_index"),
        pl.col("week_start_date").dt.month().alias("month"),
        (pl.col("promo_line_count") > 0).alias("is_promo_week"),
    )
    df = df.with_columns(
        (pl.col("month") == 12).alias("is_december"),
        (pl.col("month") == 8).alias("is_august"),
        (2 * math.pi * pl.col("iso_week") / SEASONAL_PERIOD_WEEKS).sin().alias("week_sin"),
        (2 * math.pi * pl.col("iso_week") / SEASONAL_PERIOD_WEEKS).cos().alias("week_cos"),
        (pl.col("promo_line_count") / pl.col("line_count").replace(0, None)).alias("promo_share"),
    )

    df = df.with_columns(
        pl.col("corrected_demand").shift(1).over(group).alias("lag_1"),
        pl.col("corrected_demand")
        .shift(1)
        .over(group)
        .rolling_mean(4, min_samples=1)
        .alias("rolling_mean_4"),
        pl.col("week_index").shift(1).over(group).alias("_prev_week_index"),
        pl.col("promo_share")
        .shift(1)
        .over(group)
        .rolling_mean(4, min_samples=1)
        .alias("promo_intensity_trailing4"),
        pl.col("is_censored")
        .shift(1)
        .over(group)
        .rolling_mean(13, min_samples=1)
        .alias("censoring_rate_trailing13"),
    )
    df = df.with_columns(
        (pl.col("week_index") - pl.col("_prev_week_index")).alias("weeks_since_prev_obs")
    )
    df = df.drop("_prev_week_index")

    # Cross-sectional product/store attributes -- known in advance (master
    # data, not a sales-derived signal), so safe at any horizon including
    # for a SKU with zero prior observations (this project's cold-start
    # requirement: a global pooled model can still predict from these).
    df = df.with_columns(
        (pl.col("base_price_eur") / pl.col("base_price_eur").mean().over("category")).alias(
            "price_index_vs_category"
        )
    )
    return df


def target_week_calendar(week_start_date: pl.Expr, horizon: int) -> dict[str, pl.Expr]:
    """Calendar features of the week `horizon` weeks after `week_start_date`.

    Pure date arithmetic -- always knowable in advance. Same recipe as
    EATP-016's `features/panel.py`.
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
