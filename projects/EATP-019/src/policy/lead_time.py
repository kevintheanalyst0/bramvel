"""Replenishment protection interval per SKU-store: how many weeks a
reorder must cover, and how much that interval varies.

There is no per-transfer transit-time field and no store-to-warehouse
network topology in the conformed dimensions (docs/catalogs/conformed-
dimensions.md), so "lead time" for a store cannot be looked up the way
EATP-010's procurement lead time is (fact_purchase_order_line, order to
first receipt) -- that fact only covers warehouse-bound purchase orders,
not store replenishment. docs/domains/inventory.md's own schema comment
instead describes TRANSFER_IN/OUT as modelling "weekly DC-to-store
replenishment": the review cadence is a stated business fact, so
`REVIEW_PERIOD_WEEKS = 1.0` is used directly rather than re-derived.

The *variability* around that cadence is measured, not assumed --
gap_days below, the calendar days between a SKU-store's consecutive
TRANSFER_IN events in core.fact_inventory_movement. But its raw mean is
unusable directly: docs/business/parameters.md's scaling rule shrinks
fact-row volume to the `dev` factor (0.001) while every dimension keeps
full cardinality, so a SKU-store's TRANSFER_IN events are ~1000x rarer
in the generated data than the "weekly" business narrative describes --
measured directly, the mean gap is ~546 calendar days (78 weeks), not 7.
Using that raw figure as the protection interval would be the same class
of error EATP-016/017 already hit and fixed elsewhere in this repository:
mistaking a scale-factor artefact for a real business quantity.

The fix used here: for a thinned point process (events kept independently
at some sampling rate), the *mean* inter-event gap scales with 1/rate but
the *coefficient of variation* (std / mean) does not -- thinning an
exponential-like arrival process stretches its timeline without changing
its relative shape. So this measures gap_days' coefficient of variation
(scale-invariant) and applies it to the documented true-scale mean,
instead of using the scale-distorted mean directly. Sanity check
performed while building this: two independent CV estimates -- pooled
across every gap (0.749) and averaged per-series-with-2+-gaps (0.712) --
land within 5% of each other despite very different sample sizes per
estimate, the kind of agreement a scale artefact would not produce.

Three-tier fallback for the CV estimate itself, same shape as EATP-017's
own features/panel.py censoring-correction fallback (own series -> pooled
bucket -> network): most series have too few TRANSFER_IN events at `dev`
scale to estimate their own CV (median is 1 event, i.e. 0 gaps), so most
fall back to a pooled (category, store_format) or network-wide CV.
"""

from __future__ import annotations

import polars as pl

REVIEW_PERIOD_WEEKS = 1.0
MIN_OWN_GAPS = 2  # requires >= 3 observed TRANSFER_IN events

_GAPS_QUERY = """
    with transfers as (
        select f.product_key, f.store_key, d.calendar_date
        from core.fact_inventory_movement f
        inner join core.dim_date d on f.date_key = d.date_key
        where f.movement_type = 'TRANSFER_IN' and f.store_key > 0
    )
    select
        product_key,
        store_key,
        date_diff(
            'day',
            lag(calendar_date) over (
                partition by product_key, store_key order by calendar_date
            ),
            calendar_date
        ) as gap_days
    from transfers
"""


def fetch_gaps(con) -> pl.DataFrame:
    """One row per observed TRANSFER_IN event with a predecessor, i.e. one
    row per gap. The first TRANSFER_IN of a series has no gap and is
    dropped.
    """
    gaps = con.execute(_GAPS_QUERY).pl()
    return gaps.filter(pl.col("gap_days").is_not_null())


def add_protection_interval(df: pl.DataFrame, gaps: pl.DataFrame) -> pl.DataFrame:
    """`df` must already carry `category` and `store_format` (eligibility.py).

    Adds `protection_interval_weeks_mean` (constant, `REVIEW_PERIOD_WEEKS`)
    and `protection_interval_weeks_std` (the fallback-cascaded CV scaled
    onto that constant mean).
    """
    own = gaps.group_by(["product_key", "store_key"]).agg(
        pl.len().alias("own_gap_count"),
        pl.col("gap_days").mean().alias("own_mean_days"),
        pl.col("gap_days").std().alias("own_std_days"),
    )
    own = own.with_columns((pl.col("own_std_days") / pl.col("own_mean_days")).alias("own_cv"))

    gaps_with_attrs = gaps.join(
        df.select(["product_key", "store_key", "category", "store_format"]).unique(),
        on=["product_key", "store_key"],
        how="inner",
    )
    pooled = gaps_with_attrs.group_by(["category", "store_format"]).agg(
        pl.col("gap_days").mean().alias("pooled_mean_days"),
        pl.col("gap_days").std().alias("pooled_std_days"),
    )
    pooled = pooled.with_columns(
        (pl.col("pooled_std_days") / pl.col("pooled_mean_days")).alias("pooled_cv")
    )

    network_std = gaps["gap_days"].std()
    network_mean = gaps["gap_days"].mean()
    # Guards a single-gap `gaps` table (std is undefined, i.e. None) --
    # never happens against the real warehouse (millions of TRANSFER_IN
    # events), but keeps this function total rather than crashing on a
    # degenerate input.
    network_cv = (network_std / network_mean) if network_std and network_mean else 0.0

    out = df.join(own, on=["product_key", "store_key"], how="left")
    out = out.join(pooled, on=["category", "store_format"], how="left")

    own_reliable = pl.col("own_gap_count").fill_null(0) >= MIN_OWN_GAPS
    out = out.with_columns(
        pl.when(own_reliable)
        .then(pl.col("own_cv"))
        .otherwise(pl.col("pooled_cv").fill_null(network_cv))
        .alias("protection_interval_cv"),
        pl.when(own_reliable)
        .then(pl.lit("own"))
        .otherwise(pl.lit("category_store_format_pooled"))
        .alias("lead_time_source"),
    )
    return out.with_columns(
        pl.lit(REVIEW_PERIOD_WEEKS).alias("protection_interval_weeks_mean"),
        (pl.col("protection_interval_cv") * REVIEW_PERIOD_WEEKS).alias(
            "protection_interval_weeks_std"
        ),
    )
