"""Category-week and key-SKU-month demand panels for price elasticity.

Price is derived from `core.fact_sales_line`, never from `dim_product.
base_price_eur` -- that column is Type 1 (latest value only, see its
model's own docstring: "price already flows through fact_sales_line at
transaction time, so versioning the dimension ... would multiply history
for no analytical gain"), so it cannot recover the price a SKU actually
sold at in an earlier year. `gross_sales_amount_eur / sold_quantity` is
the correct historical base price regardless of promotional flag: gross is
always pre-discount (docs/catalogs/kpi-catalog.md), so a promotional
line's discount never contaminates it.

Category elasticity uses **daily** aggregation (1,826 days, thousands of
units/category/day -- no zero-quantity cells): a category's own quantity-
weighted price barely moves week to week (~3-4% coefficient of variation
across ~5,600 idiosyncratically repriced SKUs), so weekly aggregation
(262 points) left every category's 95% CI wide enough to be uninformative.
Daily aggregation is the same panel at ~7x the observations for the same
real price variation, at the cost of one extra control block (day-of-week,
since docs/engineering/synthetic-data.md documents a Saturday-vs-Tuesday
seasonality this grain must now absorb that weekly aggregation used to
average away).

The category-week panel is kept for `src/promotion/pullforward.py`, whose
"following week(s)" event-study logic is naturally weekly.

Key-SKU grain uses monthly, network-wide aggregation: at `dev` scale,
68,000 SKUs share ~1M units/category/year (~2.9 units/SKU/year on average;
even the top SKU by revenue only reaches ~300-400 units across all 5
years), so daily or even weekly per-SKU regression has no usable power.
Monthly aggregation across all 412 stores is the finest grain a single
SKU supports without empty cells.
"""

from __future__ import annotations

import math

import polars as pl

SEASONAL_PERIOD_WEEKS = 52
TOP_N_KEY_SKUS_PER_CATEGORY = 3
MIN_KEY_SKU_MONTHS = 24
MIN_KEY_SKU_PRICE_LEVELS = 3

_CATEGORY_WEEK_QUERY = """
    select
        p.category,
        d.iso_year,
        d.iso_week,
        min(d.calendar_date) as week_start_date,
        sum(f.sold_quantity) as sold_quantity,
        sum(f.gross_sales_amount_eur) as gross_sales_amount_eur,
        sum(f.discount_amount_eur) as discount_amount_eur,
        sum(f.net_sales_amount_eur) as net_sales_amount_eur,
        sum(f.cost_amount_eur) as cost_amount_eur,
        sum(case when f.promotion_key = -1 then f.sold_quantity else 0 end)
            as promo_sold_quantity,
        count(*) filter (where f.promotion_key = -1) as promo_line_count,
        count(*) as line_count
    from core.fact_sales_line f
    inner join core.dim_date d on f.date_key = d.date_key
    inner join core.dim_product p on f.product_key = p.product_key
    where p.category is not null
    group by 1, 2, 3
"""

_CATEGORY_DAY_QUERY = """
    select
        p.category,
        d.calendar_date,
        d.day_of_week_iso,
        sum(f.sold_quantity) as sold_quantity,
        sum(f.gross_sales_amount_eur) as gross_sales_amount_eur,
        sum(f.cost_amount_eur) as cost_amount_eur,
        sum(case when f.promotion_key = -1 then f.sold_quantity else 0 end)
            as promo_sold_quantity
    from core.fact_sales_line f
    inner join core.dim_date d on f.date_key = d.date_key
    inner join core.dim_product p on f.product_key = p.product_key
    where p.category is not null
    group by 1, 2, 3
"""

_KEY_SKU_CANDIDATES_QUERY = """
    with base as (
        select
            p.category,
            p.product_key,
            p.product_id,
            p.product_name,
            sum(f.net_sales_amount_eur) as net_sales_amount_eur,
            count(distinct date_trunc('month', d.calendar_date)) as n_months,
            count(distinct round(f.gross_sales_amount_eur / nullif(f.sold_quantity, 0), 2))
                as n_price_levels
        from core.fact_sales_line f
        inner join core.dim_date d on f.date_key = d.date_key
        inner join core.dim_product p on f.product_key = p.product_key
        where p.category is not null
        group by 1, 2, 3, 4
    )
    select *
    from base
    where n_months >= ? and n_price_levels >= ?
    qualify row_number() over (partition by category order by net_sales_amount_eur desc)
        <= ?
"""

_SKU_MONTH_QUERY = """
    select
        f.product_key,
        d.year,
        d.month,
        min(d.calendar_date) as month_start_date,
        sum(f.sold_quantity) as sold_quantity,
        sum(f.gross_sales_amount_eur) as gross_sales_amount_eur,
        sum(f.net_sales_amount_eur) as net_sales_amount_eur,
        sum(f.cost_amount_eur) as cost_amount_eur,
        sum(case when f.promotion_key = -1 then f.sold_quantity else 0 end)
            as promo_sold_quantity,
        count(*) filter (where f.promotion_key = -1) as promo_line_count,
        count(*) as line_count
    from core.fact_sales_line f
    inner join core.dim_date d on f.date_key = d.date_key
    where f.product_key in (select unnest(?))
    group by 1, 2, 3
"""


def decimals_to_float(df: pl.DataFrame) -> pl.DataFrame:
    """DuckDB returns `SUM(bigint)`/decimal arithmetic as Decimal128 via
    `.pl()`, which neither numpy ufuncs (model.py's `log`) nor plain
    Python arithmetic (simulate.py) accept. Cast every such column to
    Float64 once, right after fetching, rather than at each call site."""
    decimal_cols = [name for name, dtype in df.schema.items() if dtype.base_type() == pl.Decimal]
    if not decimal_cols:
        return df
    return df.with_columns([pl.col(c).cast(pl.Float64) for c in decimal_cols])


def fetch_category_week_panel(con) -> pl.DataFrame:
    """One row per category, ISO (year, week). No zero-filling needed --
    every category sells every week at `dev` scale (verified: 262/262 weeks
    present for all 12 categories)."""
    return decimals_to_float(con.execute(_CATEGORY_WEEK_QUERY).pl())


def add_category_week_features(panel: pl.DataFrame) -> pl.DataFrame:
    df = panel.sort(["category", "week_start_date"])
    min_date = df["week_start_date"].min()
    df = df.with_columns(
        (pl.col("gross_sales_amount_eur") / pl.col("sold_quantity")).alias("price_eur"),
        (pl.col("promo_sold_quantity") / pl.col("sold_quantity")).alias("promo_share"),
        (pl.col("cost_amount_eur") / pl.col("sold_quantity")).alias("unit_cost_eur"),
        ((pl.col("week_start_date") - min_date).dt.total_days() // 7)
        .cast(pl.Int32)
        .alias("week_index"),
        pl.col("week_start_date").dt.month().alias("month"),
    )
    df = df.with_columns(
        (pl.col("month") == 12).alias("is_december"),
        (pl.col("month") == 8).alias("is_august"),
        (2 * math.pi * pl.col("iso_week") / SEASONAL_PERIOD_WEEKS).sin().alias("week_sin"),
        (2 * math.pi * pl.col("iso_week") / SEASONAL_PERIOD_WEEKS).cos().alias("week_cos"),
    )
    return df


def fetch_category_day_panel(con) -> pl.DataFrame:
    """One row per category, calendar day. No zero-filling needed -- every
    category sells every day at `dev` scale."""
    return decimals_to_float(con.execute(_CATEGORY_DAY_QUERY).pl())


def add_category_day_features(panel: pl.DataFrame) -> pl.DataFrame:
    df = panel.sort(["category", "calendar_date"])
    min_date = df["calendar_date"].min()
    df = df.with_columns(
        (pl.col("gross_sales_amount_eur") / pl.col("sold_quantity")).alias("price_eur"),
        (pl.col("promo_sold_quantity") / pl.col("sold_quantity")).alias("promo_share"),
        (pl.col("cost_amount_eur") / pl.col("sold_quantity")).alias("unit_cost_eur"),
        (pl.col("calendar_date") - min_date).dt.total_days().cast(pl.Int32).alias("day_index"),
        pl.col("calendar_date").dt.month().alias("month"),
    )
    df = df.with_columns(
        (pl.col("month") == 12).alias("is_december"),
        (pl.col("month") == 8).alias("is_august"),
        *[
            (pl.col("day_of_week_iso") == dow).alias(f"is_dow_{dow}")
            for dow in range(2, 8)  # Monday (1) is the reference level
        ],
    )
    return df


def fetch_key_sku_candidates(
    con,
    top_n: int = TOP_N_KEY_SKUS_PER_CATEGORY,
    min_months: int = MIN_KEY_SKU_MONTHS,
    min_price_levels: int = MIN_KEY_SKU_PRICE_LEVELS,
) -> pl.DataFrame:
    """Top-N SKUs by net sales per category, restricted to SKUs with enough
    history (>= min_months distinct months sold) and enough own price
    variation (>= min_price_levels distinct rounded unit prices) to
    identify a price coefficient at all."""
    return con.execute(_KEY_SKU_CANDIDATES_QUERY, [min_months, min_price_levels, top_n]).pl()


def fetch_sku_month_panel(con, product_keys: list[int]) -> pl.DataFrame:
    """One row per product_key, calendar month, network-wide (every store).
    No zero-filling: the candidate selection above already restricts to
    SKUs that sold in every month they were active, so a missing
    (product_key, month) means the SKU had not yet launched or had already
    been delisted -- correctly excluded, not a real zero to fill."""
    return decimals_to_float(con.execute(_SKU_MONTH_QUERY, [product_keys]).pl())


def add_sku_month_features(panel: pl.DataFrame) -> pl.DataFrame:
    df = panel.sort(["product_key", "month_start_date"])
    min_date = df["month_start_date"].min()
    df = df.with_columns(
        (pl.col("gross_sales_amount_eur") / pl.col("sold_quantity")).alias("price_eur"),
        (pl.col("promo_sold_quantity") / pl.col("sold_quantity")).alias("promo_share"),
        (pl.col("cost_amount_eur") / pl.col("sold_quantity")).alias("unit_cost_eur"),
        (
            (pl.col("month_start_date").dt.year() * 12 + pl.col("month_start_date").dt.month())
            - (min_date.year * 12 + min_date.month)
        ).alias("month_index"),
    )
    df = df.with_columns(
        (pl.col("month") == 12).alias("is_december"),
        (pl.col("month") == 8).alias("is_august"),
    )
    return df
