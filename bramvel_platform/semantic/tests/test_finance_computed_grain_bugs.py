"""Regression guards for two bugs found while building EATP-023 (Executive
AI Assistant), which is the first consumer to query `ebitda_margin_pct` and
`days_payable_outstanding` at a grain other than a full fiscal year:

1. `ebitda_margin_pct` raised `TypeError` for any period that captures no
   OPEX posting. `fact_gl_entry` posts OPEX exactly once per calendar
   month, on the last day (verified: 12 distinct OPEX dates in 2025, one
   per month) -- so `ebitda()` legitimately returns `NULL` for most periods,
   and dividing `None / revenue` crashed instead of propagating `None`.
2. `days_payable_outstanding` multiplied by 365 without first annualising
   its own COGS term to 365 days, unlike `inventory_turnover`'s identical
   ratio. Correct only when the queried period happens to be exactly 365
   days -- every existing caller (EATP-011/014) only ever queries a full
   fiscal year, where the missing scaling factor is 1 and the bug is
   invisible.
"""

from __future__ import annotations

import pytest

from bramvel_platform.semantic.engine.builder import QueryRequest
from bramvel_platform.semantic.engine.resolver import resolve


def test_ebitda_margin_pct_does_not_crash_on_a_period_with_no_opex_posting(con, registry):
    """A single week inside a month (never landing on the month-end OPEX
    posting date) used to raise TypeError; must now resolve to None.
    """
    rows = resolve(
        con,
        QueryRequest(
            metric="ebitda_margin_pct", period_start="2025-12-08", period_end="2025-12-14"
        ),
        registry,
    )
    assert rows == [{"ebitda_margin_pct": None}]


def test_ebitda_margin_pct_still_resolves_for_a_period_spanning_month_end(con, registry):
    rows = resolve(
        con,
        QueryRequest(
            metric="ebitda_margin_pct", period_start="2025-12-01", period_end="2025-12-31"
        ),
        registry,
    )
    value = rows[0]["ebitda_margin_pct"]
    assert value is not None
    assert -1.0 < value < 1.0


def test_days_payable_outstanding_full_year_is_unchanged_by_the_annualisation_fix(con, registry):
    """FY2025 has an annualisation factor of exactly 1 (365-day period, not
    a leap year) -- the fix must not move this figure at all.
    """
    rows = resolve(
        con,
        QueryRequest(
            metric="days_payable_outstanding", period_start="2025-01-01", period_end="2025-12-31"
        ),
        registry,
    )
    assert rows[0]["days_payable_outstanding"] == pytest.approx(136.16110719090636, rel=1e-9)


def test_days_payable_outstanding_at_monthly_grain_is_in_the_same_order_of_magnitude_as_the_full_year(
    con, registry
):
    """Before the fix, December 2025 alone returned ~1,198 days -- an ~8.8x
    inflation over the FY2025 figure -- because COGS was used raw instead of
    annualised. The fixed figure must land within a small multiple of the
    FY figure, not an order of magnitude off.
    """
    fy = resolve(
        con,
        QueryRequest(
            metric="days_payable_outstanding", period_start="2025-01-01", period_end="2025-12-31"
        ),
        registry,
    )[0]["days_payable_outstanding"]
    december = resolve(
        con,
        QueryRequest(
            metric="days_payable_outstanding", period_start="2025-12-01", period_end="2025-12-31"
        ),
        registry,
    )[0]["days_payable_outstanding"]

    assert december == pytest.approx(fy, rel=0.5)
