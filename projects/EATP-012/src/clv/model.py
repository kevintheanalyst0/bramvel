"""EATP-012's refined Customer Lifetime Value model.

docs/catalogs/kpi-catalog.md's Customer Lifetime Value entry --
Average Customer Value x Purchase Frequency x Expected Lifespan (years) x
Gross Margin % -- is `status: blocked` in
bramvel_platform/semantic/registry/customer.yaml. Its own blocked_reason:
"Expected Lifespan (years)" is a business parameter that would have to come
from docs/business/parameters.md per the hard rule against inventing
business figures, and parameters.md has no such figure. The catalog itself
calls it "a simple model" pending this project's refined version.

This module is that refined version. Two changes from a literal reading of
the catalog formula, both stated as this model's assumptions:

1. Expected Lifespan is *derived*, not invented. It comes from the
   semantic layer's own churn_rate_pct metric (docs/catalogs/kpi-catalog.md,
   bramvel_platform/semantic/engine/computed.py) -- the fraction of
   customers active in the trailing 90 days of 2024-12-31 who were *not*
   active again in the trailing 90 days of 2025-12-31. This reuses a metric
   the semantic layer already owns (docs/architecture/platform.md: "Semantic
   owns metrics") instead of asking Kevin for an assumption that would
   violate the "never invent a business figure" rule. Expected Lifespan
   (years) = 1 / churn_rate_pct, clamped to [MIN_LIFESPAN_YEARS,
   MAX_LIFESPAN_YEARS] so a near-zero churn reading for a small `dev`-scale
   segment can't blow the estimate up to an implausible number of years.

2. The four catalog terms are applied per customer, not at the aggregate
   grain the catalog defines them at. At period grain, "Average Customer
   Value" is Net Sales / Active Customers and "Purchase Frequency" is
   Transactions / Active Customers -- multiplying those two together does
   not reduce to a meaningful per-customer figure (it double-counts the
   customer-count denominator). At customer grain the same four factors are
   applied as Average Order Value (net sales / transactions) x Purchase
   Frequency (transactions, i.e. an annual visit count) x Expected Lifespan
   x Gross Margin -- and AOV x Frequency reduces exactly to the customer's
   own trailing-12-month net sales, so this model computes:

       CLV = net_sales_12mo_eur x expected_lifespan_years x gross_margin_pct

   using mart_customer.customer_rfm's trailing-12-month window (the same
   window docs/business/parameters.md's "Current date for analysis"
   snapshot, 2025-12-31, defines).

Gross Margin % is the customer's own trailing-12-month margin
(customer_rfm.gross_margin_pct_12mo, computed from actual net sales and
cost) when the customer has trailing-12-month activity to compute it from;
otherwise it falls back to the company-wide FY2025 parameter
(bramvel_platform.lib.parameters.GROSS_MARGIN, 24.8%) -- never an invented
number.

Limitation stated up front, not buried: a customer with no purchase in the
trailing 12 months has net_sales_12mo_eur = 0 and therefore CLV = 0 under
this model, even if they have a large lifetime history
(customer_rfm.net_sales_lifetime_eur). This is a *forward-looking* value
estimate -- it answers "what is this customer worth going forward, given
recent behaviour," not "what has this customer been worth historically."
The two are reported side by side in the dashboard so a lapsed high-value
customer is never presented as worthless.
"""

from __future__ import annotations

from dataclasses import dataclass

import duckdb

MIN_LIFESPAN_YEARS = 0.5
MAX_LIFESPAN_YEARS = 10.0


@dataclass(frozen=True)
class CLVAssumptions:
    """Every clamp and fallback this model applies, surfaced as data so the
    dashboard and README can state them verbatim instead of re-describing
    them from memory.
    """

    churn_rate_pct: float
    expected_lifespan_years: float
    expected_lifespan_clamped: bool
    company_gross_margin_fallback: float
    min_lifespan_years: float = MIN_LIFESPAN_YEARS
    max_lifespan_years: float = MAX_LIFESPAN_YEARS


def _expected_lifespan_years(churn_rate_pct: float) -> tuple[float, bool]:
    if churn_rate_pct is None or churn_rate_pct <= 0:
        return MAX_LIFESPAN_YEARS, True
    raw = 1.0 / churn_rate_pct
    clamped = max(MIN_LIFESPAN_YEARS, min(MAX_LIFESPAN_YEARS, raw))
    return clamped, clamped != raw


def compute_assumptions(
    con: duckdb.DuckDBPyConnection, registry: dict | None = None
) -> CLVAssumptions:
    """Resolves churn_rate_pct through the semantic layer (never
    reimplemented here) for the annual, year-over-year window: customers
    active in the trailing 90 days of 2025-12-31 vs. the trailing 90 days of
    2024-12-31 (docs/catalogs/kpi-catalog.md's Retention/Churn Rate %
    definition; the resolver derives the "prior period" window from
    period_start - 1 day, so period_start=2025-01-01 yields exactly that
    year-over-year comparison).
    """
    from bramvel_platform.lib.parameters import GROSS_MARGIN
    from bramvel_platform.semantic.engine.builder import QueryRequest
    from bramvel_platform.semantic.engine.registry import load_registry
    from bramvel_platform.semantic.engine.resolver import resolve

    registry = registry or load_registry()
    request = QueryRequest(
        metric="churn_rate_pct", period_start="2025-01-01", period_end="2025-12-31"
    )
    rows = resolve(con, request, registry)
    churn_rate_pct = rows[0]["churn_rate_pct"] if rows else None
    lifespan, clamped = _expected_lifespan_years(churn_rate_pct)
    return CLVAssumptions(
        churn_rate_pct=churn_rate_pct,
        expected_lifespan_years=lifespan,
        expected_lifespan_clamped=clamped,
        company_gross_margin_fallback=GROSS_MARGIN,
    )


def compute_customer_clv(
    con: duckdb.DuckDBPyConnection, registry: dict | None = None
) -> tuple[list[dict], CLVAssumptions]:
    """One row per identified customer in mart_customer.customer_rfm:
    customer_key, customer_id, clv_eur, the margin actually used, and
    whether it came from the customer's own trailing-12-month activity or
    the company-wide fallback.
    """
    assumptions = compute_assumptions(con, registry)
    cur = con.cursor()
    result = cur.execute("""
        SELECT
            customer_key,
            customer_id,
            loyalty_tier,
            country_code,
            net_sales_12mo_eur,
            net_sales_lifetime_eur,
            gross_margin_pct_12mo,
            is_active,
            recency_days
        FROM mart_customer.customer_rfm
    """)
    columns = [d[0] for d in result.description]
    rows = [dict(zip(columns, row, strict=True)) for row in result.fetchall()]

    for row in rows:
        margin = row["gross_margin_pct_12mo"]
        if margin is None:
            margin = assumptions.company_gross_margin_fallback
            row["margin_source"] = "company_average"
        else:
            row["margin_source"] = "customer"
        row["gross_margin_pct_used"] = margin
        row["clv_eur"] = row["net_sales_12mo_eur"] * assumptions.expected_lifespan_years * margin

    return rows, assumptions


def clv_tiers(rows: list[dict]) -> list[dict]:
    """Buckets customers into quartiles of clv_eur among those with a
    non-zero CLV (an active customer, per this model) -- Bronze/Silver/
    Gold/Platinum, distinct from dim_customer.loyalty_tier, which is a CRM
    programme tier, not a value tier. Customers with clv_eur == 0 (no
    trailing-12-month activity) form their own "Inactive" bucket rather than
    being folded into the lowest value quartile, since a 0 is not a small
    value -- it is an absence of one.
    """
    active = sorted(r["clv_eur"] for r in rows if r["clv_eur"] > 0)
    inactive_count = sum(1 for r in rows if r["clv_eur"] <= 0)

    if not active:
        return [
            {
                "tier": "Inactive",
                "customer_count": inactive_count,
                "min_clv_eur": 0,
                "max_clv_eur": 0,
            }
        ]

    def _quantile(p: float) -> float:
        idx = min(len(active) - 1, int(p * len(active)))
        return active[idx]

    q1, q2, q3 = _quantile(0.25), _quantile(0.5), _quantile(0.75)
    bounds = [
        ("Bronze", 0, q1),
        ("Silver", q1, q2),
        ("Gold", q2, q3),
        ("Platinum", q3, active[-1]),
    ]
    tiers = [
        {"tier": "Inactive", "customer_count": inactive_count, "min_clv_eur": 0, "max_clv_eur": 0}
    ]
    for name, lo, hi in bounds:
        count = sum(1 for v in active if lo < v <= hi)
        tiers.append(
            {
                "tier": name,
                "customer_count": count,
                "min_clv_eur": round(lo, 2),
                "max_clv_eur": round(hi, 2),
            }
        )
    return tiers
