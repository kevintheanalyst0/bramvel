"""Per-customer feature panel for behavioural clustering: purchase
patterns (recency, frequency, monetary), category affinity and channel --
the three inputs roadmap/charters/EATP-018.md's scope names.

Parametrized by an as-of date rather than hardcoded to history_end, so the
same function builds both the final panel (as_of = HISTORY_END, used to
fit the clustering model) and every quarter-end panel stability.py needs
to test segment stability across time. Recency uses the customer's full
lifetime purchase history up to as_of (not window-limited); frequency,
monetary, category and channel shares use a trailing 12-month window
ending at as_of -- exactly `mart_customer.customer_rfm`'s own convention
(bramvel_platform/transform/models/marts/customer/customer_rfm.sql), which
this module's own test suite checks its as_of=HISTORY_END output against.

Identity resolution follows that same mart's precedent: purchase history
is resolved through customer_id across every dim_customer Type-2 version
before aggregating (a customer's lifetime purchases are split across
several customer_key values -- see customer_rfm.sql's header comment for
why), then the *current* version's descriptive attributes are attached.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import duckdb
import numpy as np
import pandas as pd

from bramvel_platform.lib.parameters import CATEGORIES

RECENCY_WINDOW_MONTHS = 12

CATEGORY_SHARE_PREFIX = "category_share__"
CHANNEL_SHARE_PREFIX = "channel_share__"


def active_channels(con: duckdb.DuckDBPyConnection) -> list[str]:
    """Channels with at least one line of net sales anywhere in the
    warehouse's history. `dim_sales_channel.sql`'s own header comment:
    only 3 of the 6 canonical channels have any transactional data
    generated so far. Fixing the channel-share columns to that live set --
    computed once and reused for every as-of date so every panel has the
    same columns -- avoids all-zero, zero-variance columns that would
    blow up StandardScaler.
    """
    rows = con.execute("""
        select c.channel_name
        from core.fact_sales_line f
        inner join core.dim_sales_channel c on f.sales_channel_key = c.sales_channel_key
        group by 1
        having sum(f.net_sales_amount_eur) > 0
        order by 1
    """).fetchall()
    return [r[0] for r in rows]


@dataclass(frozen=True)
class FeaturePanel:
    data: pd.DataFrame
    category_columns: list[str]
    channel_columns: list[str]
    as_of: date

    @property
    def share_columns(self) -> list[str]:
        return self.category_columns + self.channel_columns


def build_feature_panel(
    con: duckdb.DuckDBPyConnection,
    as_of: date,
    channels: list[str] | None = None,
) -> FeaturePanel:
    channels = channels or active_channels(con)
    category_cols = [f"{CATEGORY_SHARE_PREFIX}{c}" for c in CATEGORIES]
    channel_cols = [f"{CHANNEL_SHARE_PREFIX}{c}" for c in channels]

    base = con.execute(
        """
        with customer_versions as (
            select customer_key, customer_id
            from core.dim_customer
            where customer_key > 0
        ),
        txns_lifetime as (
            select cv.customer_id, d.calendar_date
            from core.fact_sales_transaction t
            inner join customer_versions cv on t.customer_key = cv.customer_key
            inner join core.dim_date d on t.date_key = d.date_key
            where d.calendar_date <= ?
        ),
        recency as (
            select customer_id, max(calendar_date) as last_purchase_date
            from txns_lifetime
            group by 1
        ),
        txns_window as (
            select
                cv.customer_id,
                d.calendar_date,
                t.sales_transaction_key,
                t.net_sales_amount_eur
            from core.fact_sales_transaction t
            inner join customer_versions cv on t.customer_key = cv.customer_key
            inner join core.dim_date d on t.date_key = d.date_key
            where d.calendar_date <= ?
                and d.calendar_date > ? - interval 12 month
        ),
        freq_mon as (
            select
                customer_id,
                count(distinct sales_transaction_key) as transactions_12mo,
                sum(net_sales_amount_eur) as net_sales_12mo_eur
            from txns_window
            group by 1
        )
        select
            cd.customer_key,
            cd.customer_id,
            cd.country_code,
            coalesce(cd.loyalty_tier, 'Unknown') as loyalty_tier,
            r.last_purchase_date,
            coalesce(fm.transactions_12mo, 0) as transactions_12mo,
            coalesce(fm.net_sales_12mo_eur, 0.0) as net_sales_12mo_eur
        from core.dim_customer cd
        left join recency r on cd.customer_id = r.customer_id
        left join freq_mon fm on cd.customer_id = fm.customer_id
        where cd.is_current and cd.customer_key > 0
        """,
        [as_of, as_of, as_of],
    ).fetchdf()

    never_purchased_sentinel_days = (as_of - pd.Timestamp("2021-01-01").date()).days + 1
    base["recency_days"] = base["last_purchase_date"].apply(
        lambda d: (
            (as_of - d.date() if hasattr(d, "date") else as_of - d).days
            if pd.notna(d)
            else never_purchased_sentinel_days
        )
    )

    cat_long = con.execute(
        """
        select cv.customer_id, p.category, sum(l.net_sales_amount_eur) as spend
        from core.fact_sales_line l
        inner join (
            select customer_key, customer_id from core.dim_customer where customer_key > 0
        ) cv on l.customer_key = cv.customer_key
        inner join core.dim_date d on l.date_key = d.date_key
        inner join core.dim_product p on l.product_key = p.product_key
        where d.calendar_date <= ? and d.calendar_date > ? - interval 12 month
            and p.category is not null
        group by 1, 2
        """,
        [as_of, as_of],
    ).fetchdf()

    chan_long = con.execute(
        """
        select cv.customer_id, c.channel_name, sum(l.net_sales_amount_eur) as spend
        from core.fact_sales_line l
        inner join (
            select customer_key, customer_id from core.dim_customer where customer_key > 0
        ) cv on l.customer_key = cv.customer_key
        inner join core.dim_date d on l.date_key = d.date_key
        inner join core.dim_sales_channel c on l.sales_channel_key = c.sales_channel_key
        where d.calendar_date <= ? and d.calendar_date > ? - interval 12 month
            and c.channel_name = any(?)
        group by 1, 2
        """,
        [as_of, as_of, channels],
    ).fetchdf()

    panel = base.set_index("customer_id")

    for prefix, cols, long_df, col_name in (
        (CATEGORY_SHARE_PREFIX, list(CATEGORIES), cat_long, "category"),
        (CHANNEL_SHARE_PREFIX, channels, chan_long, "channel_name"),
    ):
        if long_df.empty:
            wide = pd.DataFrame(0.0, index=panel.index, columns=cols)
        else:
            wide = long_df.pivot_table(
                index="customer_id", columns=col_name, values="spend", fill_value=0.0
            )
            wide = wide.reindex(columns=cols, fill_value=0.0)
            wide = wide.reindex(index=panel.index, fill_value=0.0)
        wide.columns = [f"{prefix}{c}" for c in cols]
        panel = panel.join(wide)

    # A single denominator (line-level spend, category grouping) for both
    # category and channel shares so the two sets are on the same basis --
    # both are aggregated from the same fact_sales_line rows, just grouped
    # differently, so their totals agree exactly.
    total_line_spend = cat_long.groupby("customer_id")["spend"].sum()
    denom = total_line_spend.reindex(panel.index).fillna(0.0)
    denom_safe = denom.replace(0.0, np.nan)
    for col in category_cols + channel_cols:
        panel[col] = (panel[col] / denom_safe).fillna(0.0)

    panel["avg_order_value_eur"] = (
        panel["net_sales_12mo_eur"] / panel["transactions_12mo"].replace(0, np.nan)
    ).fillna(0.0)

    panel = panel.reset_index()
    return FeaturePanel(
        data=panel, category_columns=category_cols, channel_columns=channel_cols, as_of=as_of
    )
