"""Cluster profiling: a business name, a profile and a commercial
recommendation for every segment KMeans found -- roadmap/charters/
EATP-018.md's acceptance criterion: "Every segment has a name, a profile
and a commercial recommendation."

Naming is data-driven, not a hardcoded index -> name lookup: KMeans
cluster indices are arbitrary and can reorder between runs (different
random_state, different k), so each cluster's own mean recency/frequency/
monetary and category concentration decide its name every time this runs.

Three name families, applied in priority order:
  1. Dormant / Never Active -- essentially zero trailing-12-month spend.
  2. Category Specialists -- <category> -- one category is a clear
     majority of the cluster's own spend (>= SPECIALIST_CATEGORY_SHARE).
  3. Everything else ("general" clusters, no category standing out) --
     ranked by average monetary value and named from GENERAL_NAME_BANK,
     highest value first.
"""

from __future__ import annotations

import pandas as pd

from .features import CATEGORY_SHARE_PREFIX, CHANNEL_SHARE_PREFIX

DORMANT_MONETARY_THRESHOLD_EUR = 1.0
SPECIALIST_CATEGORY_SHARE_THRESHOLD = 0.30

GENERAL_NAME_BANK = [
    "Loyal Customers",
    "Core Regulars",
    "Promising Shoppers",
    "Occasional Shoppers",
]


def _recommendation(segment_name: str, top_category: str, top_channel: str) -> str:
    if segment_name == "Dormant / Never Active":
        return (
            "No purchase in the trailing 12 months (many never purchased at all). "
            "Low-cost reactivation email only; exclude from paid marketing spend."
        )
    if segment_name.startswith("Category Specialists"):
        return (
            f"Concentrates spend in {top_category}, mainly through {top_channel}. "
            f"Lead campaign creative with {top_category} and cross-sell adjacent categories."
        )
    if segment_name == "Loyal Customers":
        return (
            f"Highest value and frequency among active customers, buying mainly through "
            f"{top_channel}. Protect with loyalty-tier perks, early access and referral "
            f"incentives."
        )
    return (
        f"Broad-basket, moderate-value shoppers via {top_channel} with no strong category "
        f"skew. Grow value with cross-category bundles and frequency-building offers."
    )


def profile_clusters(
    labeled: pd.DataFrame, category_columns: list[str], channel_columns: list[str]
) -> pd.DataFrame:
    """`labeled` is the feature panel with a `cluster` column (integer
    label) added. Returns one row per cluster: size, share of customers,
    mean recency/frequency/monetary, top category and channel, name,
    profile description input and commercial recommendation.
    """
    stats = labeled.groupby("cluster").agg(
        customer_count=("customer_id", "count"),
        avg_recency_days=("recency_days", "mean"),
        avg_transactions_12mo=("transactions_12mo", "mean"),
        avg_net_sales_12mo_eur=("net_sales_12mo_eur", "mean"),
        total_net_sales_12mo_eur=("net_sales_12mo_eur", "sum"),
    )
    cat_means = labeled.groupby("cluster")[category_columns].mean()
    chan_means = labeled.groupby("cluster")[channel_columns].mean()

    top_category, top_channel, top_category_share = {}, {}, {}
    for c in stats.index:
        top_category[c] = cat_means.loc[c].idxmax().replace(CATEGORY_SHARE_PREFIX, "")
        top_category_share[c] = float(cat_means.loc[c].max())
        top_channel[c] = chan_means.loc[c].idxmax().replace(CHANNEL_SHARE_PREFIX, "")

    names: dict[int, str] = {}
    general_clusters = []
    for c in stats.index:
        if stats.loc[c, "avg_net_sales_12mo_eur"] < DORMANT_MONETARY_THRESHOLD_EUR:
            names[c] = "Dormant / Never Active"
        elif top_category_share[c] >= SPECIALIST_CATEGORY_SHARE_THRESHOLD:
            names[c] = f"Category Specialists -- {top_category[c]}"
        else:
            general_clusters.append(c)

    general_clusters.sort(key=lambda c: stats.loc[c, "avg_net_sales_12mo_eur"], reverse=True)
    for i, c in enumerate(general_clusters):
        names[c] = (
            GENERAL_NAME_BANK[i] if i < len(GENERAL_NAME_BANK) else f"General Segment {i + 1}"
        )

    stats = stats.reset_index()
    stats["segment_name"] = stats["cluster"].map(names)
    stats["top_category"] = stats["cluster"].map(top_category)
    stats["top_category_share"] = stats["cluster"].map(top_category_share)
    stats["top_channel"] = stats["cluster"].map(top_channel)
    stats["commercial_recommendation"] = stats.apply(
        lambda row: _recommendation(row["segment_name"], row["top_category"], row["top_channel"]),
        axis=1,
    )

    total_customers = len(labeled)
    total_revenue = labeled["net_sales_12mo_eur"].sum()
    stats["customer_share"] = stats["customer_count"] / total_customers
    stats["revenue_share"] = stats["total_net_sales_12mo_eur"] / total_revenue

    return stats.sort_values("total_net_sales_12mo_eur", ascending=False).reset_index(drop=True)


def _top20_share(values: pd.Series) -> float:
    ranked = values.sort_values(ascending=False)
    total = ranked.sum()
    if not total:
        return 0.0
    top20_n = max(1, round(len(ranked) * 0.20))
    return float(ranked.iloc[:top20_n].sum() / total)


def pareto_check(labeled: pd.DataFrame, customer_rfm: pd.DataFrame) -> dict:
    """Top-20%-of-customers revenue share, for comparison against
    docs/engineering/synthetic-data.md's documented Pareto pattern (top
    20% of customers = 58% of identified revenue) -- acceptance criterion:
    "Segment revenue distribution reflects the generator's Pareto
    pattern."

    Two bases, because they answer different questions:
      - trailing_12mo_all_customers: revenue concentration within the
        exact population and window the segments themselves are built
        on (all 15,000 current customers, trailing 12 months -- includes
        the ~39% who have never purchased at all, so it reads *more*
        concentrated than the documented figure by construction).
      - lifetime_ever_purchased: the apples-to-apples comparison against
        the documented pattern -- lifetime net sales, restricted to
        customers who have transacted at least once (the population
        "identified revenue" is actually earned from).
    """
    ever_purchased = customer_rfm[customer_rfm["net_sales_lifetime_eur"] > 0]
    return {
        "documented_pattern": 0.58,
        "trailing_12mo_all_customers_top20_share": _top20_share(labeled["net_sales_12mo_eur"]),
        "lifetime_ever_purchased_top20_share": _top20_share(
            ever_purchased["net_sales_lifetime_eur"]
        ),
        "lifetime_ever_purchased_n": len(ever_purchased),
    }
