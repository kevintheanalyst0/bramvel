from __future__ import annotations

from eatp018_src.clustering.features import active_channels, build_feature_panel

from bramvel_platform.lib.db import get_duckdb_connection
from bramvel_platform.lib.parameters import HISTORY_END


def test_active_channels_returns_a_nonempty_subset(mart_customer_rfm_built):
    con = get_duckdb_connection(read_only=True)
    channels = active_channels(con)
    con.close()
    assert channels
    assert len(channels) <= 6  # dim_sales_channel's 6 canonical channels is the ceiling


def test_feature_panel_matches_customer_rfm_at_history_end(mart_customer_rfm_built):
    """build_feature_panel is a from-scratch reimplementation of
    mart_customer.customer_rfm's own recency/frequency/monetary logic
    (needed so it can be recomputed at arbitrary quarter-end as_of dates
    for stability.py), so at as_of = HISTORY_END the two must agree
    exactly -- this pins that agreement as a regression test.
    """
    con = get_duckdb_connection(read_only=True)
    channels = active_channels(con)
    panel = build_feature_panel(con, HISTORY_END, channels=channels)
    rfm = con.execute("select * from mart_customer.customer_rfm").fetchdf().set_index("customer_id")
    con.close()

    mine = panel.data.set_index("customer_id")
    joined = mine.join(rfm, lsuffix="_mine", rsuffix="_mart")

    has_recency = joined["recency_days_mart"].notna()
    assert (
        joined.loc[has_recency, "recency_days_mine"] == joined.loc[has_recency, "recency_days_mart"]
    ).all()
    assert (joined["transactions_12mo_mine"] == joined["transactions_12mo_mart"]).all()
    assert (
        (joined["net_sales_12mo_eur_mine"] - joined["net_sales_12mo_eur_mart"]).abs() < 0.01
    ).all()


def test_category_and_channel_shares_sum_to_one_for_active_customers(mart_customer_rfm_built):
    con = get_duckdb_connection(read_only=True)
    channels = active_channels(con)
    panel = build_feature_panel(con, HISTORY_END, channels=channels)
    con.close()

    df = panel.data
    active = df[df["net_sales_12mo_eur"] > 0]
    assert len(active) > 0
    cat_sum = active[panel.category_columns].sum(axis=1)
    chan_sum = active[panel.channel_columns].sum(axis=1)
    assert (cat_sum.sub(1.0).abs() < 1e-6).all()
    assert (chan_sum.sub(1.0).abs() < 1e-6).all()


def test_inactive_customers_have_zero_shares(mart_customer_rfm_built):
    con = get_duckdb_connection(read_only=True)
    channels = active_channels(con)
    panel = build_feature_panel(con, HISTORY_END, channels=channels)
    con.close()

    df = panel.data
    inactive = df[df["net_sales_12mo_eur"] == 0]
    assert len(inactive) > 0
    assert (inactive[panel.category_columns + panel.channel_columns] == 0).all().all()
