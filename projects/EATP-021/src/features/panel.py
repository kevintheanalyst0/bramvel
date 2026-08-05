"""Daily operational-volume panel across three streams and leak-free feature
engineering.

Grain: one row per (series_type, series_key, calendar_date). Three series
types, each built from the fact table `docs/domains/*.md` assigns it:

| series_type          | series_key                | Source                          | volume            |
|-----------------------|---------------------------|----------------------------------|--------------------|
| `store_txn`           | `{country_code}_{format}` | `core.fact_sales_transaction`, channel = Store, real stores only | transaction count |
| `warehouse_throughput`| `warehouse_id`            | `core.fact_shipment`, dispatch date, real warehouses only | shipment count |
| `service_case`        | `country_code`            | `core.fact_service_case`, opened date | case count |

Store transactions are grouped by (country, store_format) rather than by
individual store: `dim_department`'s 86 store_operations departments are
themselves grouped by (country_code, store_format) --
`bramvel_platform/source_systems/entities/department.py` -- not one
department per store, so this is the finest grain a labour translation can
actually be attributed at (see ../labour.py). 6 countries x 3 formats = 18
series (some may be entirely zero if a format doesn't trade in a country in
this synthetic data; zero is a real value, not dropped).

18 + 22 warehouses (8 DC + 14 regional) + 6 countries = 46 series total.

"No feature uses information unavailable at forecast time" (same governing
rule EATP-016/017 applied to their own panels):
  - calendar features of the *target* day (day-of-week, month, December/
    August flags, `is_holiday`) are pure date arithmetic (`is_holiday` from
    ../holidays.py's hand-built calendar, not from sales data) -- always
    knowable in advance for any horizon.
  - every volume-derived feature (lags, rolling means) is shifted so the
    value attached to origin day t only uses actuals from day <= t.
"""

from __future__ import annotations

import math
from datetime import date

import polars as pl

from .. import holidays

DAY_SECONDS = 1
SEASONAL_PERIOD_DAYS = 365
WEEK_PERIOD_DAYS = 7
LAGS = (1, 7, 14, 28, 42, 365)
ROLLING_WINDOWS = (7, 28)
GROUP = ("series_type", "series_key")

_STORE_TXN_QUERY = """
    select
        s.country_code || '_' || s.store_format as series_key,
        s.country_code as series_country,
        s.store_format as series_attr,
        d.calendar_date,
        count(*) as volume
    from core.fact_sales_transaction f
    inner join core.dim_date d on f.date_key = d.date_key
    inner join core.dim_store s on f.store_key = s.store_key and s.is_current
    inner join core.dim_sales_channel c on f.sales_channel_key = c.sales_channel_key
    where f.store_key > 0 and c.channel_name = 'Store'
    group by 1, 2, 3, 4
"""

_WAREHOUSE_QUERY = """
    select
        w.warehouse_id as series_key,
        w.country_code as series_country,
        w.warehouse_type as series_attr,
        d.calendar_date,
        count(*) as volume
    from core.fact_shipment f
    inner join core.dim_date d on f.dispatch_date_key = d.date_key
    inner join core.dim_warehouse w on f.warehouse_key = w.warehouse_key and w.is_current
    where f.warehouse_key > 0
    group by 1, 2, 3, 4
"""

_SERVICE_CASE_QUERY = """
    select
        g.country_code as series_key,
        g.country_code as series_country,
        cast(null as varchar) as series_attr,
        d.calendar_date,
        count(*) as volume
    from core.fact_service_case f
    inner join core.dim_date d on f.opened_date_key = d.date_key
    inner join core.dim_geography g on f.geography_key = g.geography_key
    where f.geography_key > 0
    group by 1, 2, 3, 4
"""

_DATE_SPINE_QUERY = """
    select calendar_date from core.dim_date where calendar_date between ? and ? order by calendar_date
"""


def fetch_raw(con) -> pl.DataFrame:
    """One row per (series_type, series_key, calendar_date) that actually had
    volume -- three streams unioned under a common shape.
    """
    store_txn = (
        con.execute(_STORE_TXN_QUERY).pl().with_columns(pl.lit("store_txn").alias("series_type"))
    )
    warehouse = (
        con.execute(_WAREHOUSE_QUERY)
        .pl()
        .with_columns(pl.lit("warehouse_throughput").alias("series_type"))
    )
    service_case = (
        con.execute(_SERVICE_CASE_QUERY)
        .pl()
        .with_columns(pl.lit("service_case").alias("series_type"))
    )
    cols = ["series_type", "series_key", "series_country", "series_attr", "calendar_date", "volume"]
    return pl.concat(
        [store_txn.select(cols), warehouse.select(cols), service_case.select(cols)], how="vertical"
    )


def build_date_spine(con, start_date: date, end_date: date) -> pl.DataFrame:
    """Every calendar day between start_date and end_date, from dim_date's
    full spine (2020-01-01..2029-12-31), so this covers both the training
    history and the forecast horizon.
    """
    return con.execute(_DATE_SPINE_QUERY, [start_date, end_date]).pl()


def build_full_grid(raw: pl.DataFrame, date_spine: pl.DataFrame) -> pl.DataFrame:
    """Cross join every series that ever had volume against every day in the
    spine, zero-filling days with none.

    A missing series-day is a real zero (nothing happened that day), not
    missing data -- silently dropping it would understate the seasonal-naive
    baseline's lag-7/365 lookups and every accuracy metric, same reasoning
    as EATP-016/017's own `build_full_grid`.
    """
    series = raw.select("series_type", "series_key", "series_country", "series_attr").unique()
    grid = series.join(date_spine, how="cross")
    panel = grid.join(
        raw.select("series_type", "series_key", "calendar_date", "volume"),
        on=["series_type", "series_key", "calendar_date"],
        how="left",
    )
    panel = panel.with_columns(pl.col("volume").fill_null(0))
    return panel.sort(["series_type", "series_key", "calendar_date"])


def _holiday_lookup(countries: list[str], start_year: int, end_year: int) -> pl.DataFrame:
    """One row per (country_code, calendar_date) holiday -- a join table, not
    a per-row Expr, since ../holidays.py's calendar isn't a pl-native
    function.
    """
    rows = [
        {"series_country": c, "calendar_date": d}
        for c in countries
        for d in holidays.holiday_set(start_year, end_year, c)
    ]
    if not rows:
        return pl.DataFrame(
            schema={"series_country": pl.Utf8, "calendar_date": pl.Date, "is_holiday": pl.Boolean}
        )
    return pl.DataFrame(rows).with_columns(pl.lit(True).alias("is_holiday"))


def add_features(panel: pl.DataFrame, history_start: date) -> pl.DataFrame:
    """Attach every leak-free feature used by the candidate models.

    `day_index` and the calendar/holiday flags describe the row's own
    (origin) day. Horizon-specific target-day calendar features are added
    separately by `add_target_day_calendar`.
    """
    df = panel.sort(["series_type", "series_key", "calendar_date"])
    group = list(GROUP)

    years = sorted({d.year for d in [df["calendar_date"].min(), df["calendar_date"].max()]})
    countries = df["series_country"].unique().drop_nulls().to_list()
    holiday_lookup = _holiday_lookup(countries, min(years) - 1, max(years) + 1)

    df = df.with_columns(
        (pl.col("calendar_date") - history_start).dt.total_days().cast(pl.Int32).alias("day_index"),
        pl.col("calendar_date").dt.weekday().alias("day_of_week_iso"),  # Monday=1..Sunday=7
        pl.col("calendar_date").dt.month().alias("month"),
    )
    df = df.with_columns(
        (pl.col("day_of_week_iso") >= 6).alias("is_weekend"),
        (pl.col("month") == 12).alias("is_december"),
        (pl.col("month") == 8).alias("is_august"),
        (2 * math.pi * pl.col("day_of_week_iso") / WEEK_PERIOD_DAYS).sin().alias("dow_sin"),
        (2 * math.pi * pl.col("day_of_week_iso") / WEEK_PERIOD_DAYS).cos().alias("dow_cos"),
        (2 * math.pi * pl.col("month") / 12).sin().alias("month_sin"),
        (2 * math.pi * pl.col("month") / 12).cos().alias("month_cos"),
    )
    df = df.join(holiday_lookup, on=["series_country", "calendar_date"], how="left").with_columns(
        pl.col("is_holiday").fill_null(False)
    )

    df = df.with_columns([pl.col("volume").shift(h).over(group).alias(f"lag_{h}") for h in LAGS])
    df = df.with_columns(
        [
            pl.col("volume").shift(1).over(group).rolling_mean(w).alias(f"rolling_mean_{w}")
            for w in ROLLING_WINDOWS
        ]
    )
    return df


def add_target_day_calendar(df: pl.DataFrame, horizon: int) -> pl.DataFrame:
    """Calendar/holiday features of the day `horizon` days after
    `calendar_date` -- pure date arithmetic plus a holiday-calendar join, so
    always knowable in advance, safe at any horizon including the true
    forecast frontier.
    """
    target_date = pl.col("calendar_date") + pl.duration(days=horizon)
    target_dow = target_date.dt.weekday()
    target_month = target_date.dt.month()
    df = df.with_columns(
        target_date.alias("target_date"),
        target_dow.alias("target_dow"),
        target_month.alias("target_month"),
        (target_dow >= 6).alias("target_is_weekend"),
        (target_month == 12).alias("target_is_december"),
        (target_month == 8).alias("target_is_august"),
        (2 * math.pi * target_dow / WEEK_PERIOD_DAYS).sin().alias("target_dow_sin"),
        (2 * math.pi * target_dow / WEEK_PERIOD_DAYS).cos().alias("target_dow_cos"),
        (2 * math.pi * target_month / 12).sin().alias("target_month_sin"),
        (2 * math.pi * target_month / 12).cos().alias("target_month_cos"),
    )
    years = sorted({d.year for d in [df["calendar_date"].min(), df["calendar_date"].max()]})
    countries = df["series_country"].unique().drop_nulls().to_list()
    holiday_lookup = _holiday_lookup(countries, min(years) - 1, max(years) + 2).rename(
        {"calendar_date": "target_date", "is_holiday": "target_is_holiday"}
    )
    df = df.join(holiday_lookup, on=["series_country", "target_date"], how="left").with_columns(
        pl.col("target_is_holiday").fill_null(False)
    )
    return df
