"""Integration tests for src/briefing/generator.py against the built `dev`
warehouse.
"""

from __future__ import annotations

from datetime import date

import pytest
from eatp023_src.briefing.generator import (
    generate_briefing,
    last_complete_iso_week,
    last_complete_month,
)
from eatp023_src.briefing.roles import ROLES

AS_OF = date(2025, 12, 31)


def test_last_complete_iso_week_backs_off_from_a_mid_week_as_of_date():
    # 2025-12-31 is a Wednesday -- its own ISO week (Dec 29-Jan 4) is
    # incomplete, so the prior Monday-Sunday week is used.
    start, end = last_complete_iso_week(AS_OF)
    assert (start, end) == (date(2025, 12, 22), date(2025, 12, 28))


def test_last_complete_iso_week_on_a_sunday_uses_that_weeks_own_end():
    start, end = last_complete_iso_week(date(2025, 12, 28))
    assert (start, end) == (date(2025, 12, 22), date(2025, 12, 28))


def test_last_complete_month_on_the_months_last_day_uses_that_month():
    start, end = last_complete_month(date(2025, 12, 31))
    assert (start, end) == (date(2025, 12, 1), date(2025, 12, 31))


def test_last_complete_month_mid_month_uses_the_prior_month():
    start, end = last_complete_month(date(2025, 12, 15))
    assert (start, end) == (date(2025, 11, 1), date(2025, 11, 30))


def test_last_complete_month_handles_a_january_as_of_date():
    start, end = last_complete_month(date(2026, 1, 15))
    assert (start, end) == (date(2025, 12, 1), date(2025, 12, 31))


@pytest.mark.parametrize("role_code", list(ROLES))
def test_generate_briefing_produces_every_headline_metric_for_every_role(
    con, registry, warehouse_built, role_code
):
    briefing = generate_briefing(con, role_code, AS_OF, registry)
    role = ROLES[role_code]
    assert len(briefing.headline) == len(role.headline)
    assert {h.metric for h in briefing.headline} == {spec.name for spec in role.headline}


@pytest.mark.parametrize("role_code", list(ROLES))
def test_generate_briefing_decomposition_is_present_and_labelled(
    con, registry, warehouse_built, role_code
):
    briefing = generate_briefing(con, role_code, AS_OF, registry)
    assert briefing.decomposition is not None
    assert briefing.decomposition.metric == ROLES[role_code].decomposition_metric
    assert len(briefing.decomposition.contributions) > 0


@pytest.mark.parametrize("role_code", list(ROLES))
def test_top_movers_are_a_subset_of_headline_metrics_ranked_by_priority(
    con, registry, warehouse_built, role_code
):
    briefing = generate_briefing(con, role_code, AS_OF, registry)
    headline_metrics = {h.metric for h in briefing.headline}
    assert {m.metric for m in briefing.top_movers} <= headline_metrics
    scores = [m.priority_score for m in briefing.top_movers]
    assert scores == sorted(scores, reverse=True)


def test_monthly_cadence_metrics_do_not_crash_on_a_no_opex_week(con, registry, warehouse_built):
    """Regression guard for the bug this project found in shared code
    (bramvel_platform/semantic/engine/computed.py): CFO's EBITDA/EBITDA
    Margin %/Operating Expenses must resolve to real numbers, not crash or
    silently go None, once cadence routes them to a full calendar month.
    """
    briefing = generate_briefing(con, "cfo", AS_OF, registry)
    monthly = {h.metric: h for h in briefing.headline if h.cadence == "monthly"}
    assert set(monthly) == {
        "ebitda",
        "ebitda_margin_pct",
        "operating_expenses",
        "days_payable_outstanding",
    }
    for h in monthly.values():
        assert h.current_value is not None, h.metric
