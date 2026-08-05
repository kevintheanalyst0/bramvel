"""RFM segmentation -- the interpretable baseline the charter requires
alongside the behavioural clustering (roadmap/charters/EATP-018.md's scope:
"RFM segmentation as the interpretable baseline").

Reuses EATP-012's `mart_customer.customer_rfm` (recency_days,
transactions_12mo, net_sales_12mo_eur) rather than recomputing R/F/M from
scratch: this mart already is the canonical per-customer RFM snapshot as of
`docs/business/parameters.md`'s "current date for analysis" (2025-12-31),
and re-deriving it here would duplicate logic the platform already owns
(`docs/architecture/platform.md`: "Warehouse owns grain").

Quintile scoring and the R/F -> segment mapping are the standard RFM
segmentation heuristic used by RFM tooling (e.g. Putler, Optimove): score
each of Recency, Frequency, Monetary into quintiles 1 (worst) - 5 (best),
then classify primarily on the Recency/Frequency combination (Monetary
narrows two ambiguous cases). This is a *baseline* by design -- it exists
for comparison against the clustering result, not as the platform's final
segmentation.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

QUINTILES = 5


def score_quintile(values: pd.Series, higher_is_better: bool) -> pd.Series:
    """1 (worst) - 5 (best) quintile score. Ties share a score (average
    rank). Caller must pass a series with no nulls -- see
    `compute_rfm_baseline`'s own docstring for why customers with no
    purchase history are scored separately rather than folded in here.
    """
    pct = values.rank(pct=True, method="average")
    if not higher_is_better:
        pct = 1 - pct
    return np.ceil(pct * QUINTILES).clip(1, QUINTILES).astype(int)


def rfm_segment(r: int, f: int) -> str:
    """Standard R/F segment grid (Monetary already informed which
    customers rank high on F, so it is not re-checked here -- the common
    simplification this heuristic uses). Priority-ordered: the first
    matching rule wins. `r`, `f` are 1-5 quintile scores.
    """
    if r >= 4 and f >= 4:
        return "Champions"
    if f >= 4:
        return "Loyal Customers"
    if r >= 4 and f <= 2:
        return "New Customers"
    if r == 3 and f <= 2:
        return "Promising"
    if r <= 2 and f >= 4:
        return "Can't Lose Them"
    if r <= 2 and f == 3:
        return "At Risk"
    if r == 2 and f <= 2:
        return "About To Sleep"
    if r == 1 and f <= 2:
        return "Lost"
    return "Needs Attention"


NEVER_PURCHASED_SEGMENT = "Never Purchased"


def compute_rfm_baseline(customer_rfm: pd.DataFrame) -> pd.DataFrame:
    """`customer_rfm` is `mart_customer.customer_rfm` read into a
    DataFrame. Returns it with r_score, f_score, m_score and
    rfm_segment columns added.

    Customers with no purchase anywhere in the warehouse's history
    (`recency_days` null -- 39% of the base at `dev` scale, docs/domains/
    customer.md's loyalty-vs-activation gap) are scored and segmented
    separately as `NEVER_PURCHASED_SEGMENT`, not folded into the same
    quintile ranking as customers who have bought something. Percentile-
    rank quintiles break down when 39% of the population is tied at one
    sentinel "worse than everyone" value: that single tied block eats the
    bottom two fifths of the percentile range, compressing every customer
    who *has* purchased into the top three quintiles regardless of how
    recent or frequent their real activity actually is (verified: with
    the tied block included, no genuine purchaser could even score
    R = 1). Scoring the two populations separately keeps quintiles
    meaningful for customers who have real R/F/M values to rank, and
    gives "never activated" its own explicit, correctly-labelled bucket
    instead of an artifact of tie-handling -- the same split behavioural
    clustering's own profiling.py makes (its "Dormant / Never Active"
    segment).
    """
    out = customer_rfm.copy()
    has_history = out["recency_days"].notna()

    out["r_score"] = 0
    out["f_score"] = 0
    out["m_score"] = 0
    out.loc[has_history, "r_score"] = score_quintile(
        out.loc[has_history, "recency_days"], higher_is_better=False
    )
    out.loc[has_history, "f_score"] = score_quintile(
        out.loc[has_history, "transactions_12mo"], higher_is_better=True
    )
    out.loc[has_history, "m_score"] = score_quintile(
        out.loc[has_history, "net_sales_12mo_eur"], higher_is_better=True
    )

    out["rfm_segment"] = NEVER_PURCHASED_SEGMENT
    out.loc[has_history, "rfm_segment"] = [
        rfm_segment(r, f)
        for r, f in zip(
            out.loc[has_history, "r_score"], out.loc[has_history, "f_score"], strict=True
        )
    ]
    return out


def segment_summary(scored: pd.DataFrame) -> pd.DataFrame:
    """One row per RFM segment: size, share of customers, mean R/F/M
    scores, total and mean net_sales_12mo_eur -- the table the README
    reports as the baseline.
    """
    total_customers = len(scored)
    total_revenue = scored["net_sales_12mo_eur"].sum()
    grouped = (
        scored.groupby("rfm_segment")
        .agg(
            customer_count=("customer_id", "count"),
            avg_recency_days=("recency_days", "mean"),
            avg_transactions_12mo=("transactions_12mo", "mean"),
            avg_net_sales_12mo_eur=("net_sales_12mo_eur", "mean"),
            total_net_sales_12mo_eur=("net_sales_12mo_eur", "sum"),
        )
        .reset_index()
    )
    grouped["customer_share"] = grouped["customer_count"] / total_customers
    grouped["revenue_share"] = grouped["total_net_sales_12mo_eur"] / total_revenue
    return grouped.sort_values("total_net_sales_12mo_eur", ascending=False).reset_index(drop=True)
