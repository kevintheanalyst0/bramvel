from __future__ import annotations

import pandas as pd
from eatp018_src.clustering.profiling import pareto_check, profile_clusters


def _labeled_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "customer_id": ["A", "B", "C", "D", "E", "F"],
            "recency_days": [5, 10, 400, 420, 40, 50],
            "transactions_12mo": [30, 28, 0, 0, 8, 7],
            "net_sales_12mo_eur": [3000.0, 2800.0, 0.0, 0.0, 700.0, 650.0],
            "cluster": [0, 0, 1, 1, 2, 2],
            "category_share__Baby": [0.1, 0.1, 0.0, 0.0, 0.9, 0.85],
            "category_share__Grocery": [0.9, 0.9, 0.0, 0.0, 0.1, 0.15],
            "channel_share__Store": [1.0, 1.0, 0.0, 0.0, 1.0, 1.0],
        }
    )


def test_profile_clusters_names_every_cluster_and_gives_a_recommendation():
    df = _labeled_frame()
    profile = profile_clusters(
        df, ["category_share__Baby", "category_share__Grocery"], ["channel_share__Store"]
    )
    assert len(profile) == 3
    assert profile["segment_name"].notna().all()
    assert (profile["commercial_recommendation"].str.len() > 0).all()


def test_profile_clusters_flags_dormant_cluster():
    df = _labeled_frame()
    profile = profile_clusters(
        df, ["category_share__Baby", "category_share__Grocery"], ["channel_share__Store"]
    )
    dormant = profile[profile["cluster"] == 1].iloc[0]
    assert dormant["segment_name"] == "Dormant / Never Active"


def test_profile_clusters_flags_category_specialist():
    df = _labeled_frame()
    profile = profile_clusters(
        df, ["category_share__Baby", "category_share__Grocery"], ["channel_share__Store"]
    )
    specialist = profile[profile["cluster"] == 2].iloc[0]
    assert "Category Specialists" in specialist["segment_name"]
    assert "Baby" in specialist["segment_name"]


def test_profile_clusters_revenue_and_customer_shares_sum_to_one():
    df = _labeled_frame()
    profile = profile_clusters(
        df, ["category_share__Baby", "category_share__Grocery"], ["channel_share__Store"]
    )
    assert abs(profile["customer_share"].sum() - 1.0) < 1e-9
    assert abs(profile["revenue_share"].sum() - 1.0) < 1e-9


def test_pareto_check_top20_share_is_between_0_and_1():
    df = _labeled_frame()
    customer_rfm = pd.DataFrame(
        {
            "customer_id": ["A", "B", "C", "D", "E", "F"],
            "net_sales_lifetime_eur": [30000.0, 28000.0, 0.0, 0.0, 7000.0, 6500.0],
        }
    )
    result = pareto_check(df, customer_rfm)
    assert 0.0 <= result["trailing_12mo_all_customers_top20_share"] <= 1.0
    assert 0.0 <= result["lifetime_ever_purchased_top20_share"] <= 1.0
    assert result["documented_pattern"] == 0.58
