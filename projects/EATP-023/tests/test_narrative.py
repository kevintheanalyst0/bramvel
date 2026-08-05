"""Unit tests for src/briefing/narrative.py and formatting.py -- pure
functions over synthetic `Briefing` objects, no warehouse needed. Covers
the percentage-point vs. relative-change bug found while building this
project: a rate metric (format="percent") whose prior value is near zero or
crosses sign must never show a nonsensical relative "% of a %" figure.
"""

from __future__ import annotations

from eatp023_src.anomaly.detector import AnomalyResult
from eatp023_src.briefing.formatting import format_headline_change
from eatp023_src.briefing.generator import Briefing, HeadlineResult, MoverItem
from eatp023_src.briefing.narrative import build_narrative

NO_ANOMALY = AnomalyResult(
    current_value=0.0, baseline_median=0.0, modified_z=0.1, is_anomaly=False, history_weeks=12
)


def _headline(**overrides) -> HeadlineResult:
    defaults = dict(
        metric="net_sales",
        display_name="Net Sales",
        format="currency_eur",
        direction="higher_is_better",
        cadence="weekly",
        period_start="2025-12-22",
        period_end="2025-12-28",
        formula="SUM(net_sales_amount_eur)",
        current_value=248_359.27,
        prior_value=241_486.03,
        delta=6_873.24,
        delta_pct=0.0285,
        anomaly=NO_ANOMALY,
    )
    defaults.update(overrides)
    return HeadlineResult(**defaults)


def test_format_headline_change_uses_percentage_points_for_a_rate_metric_crossing_zero():
    # Like-for-Like Sales % moving from -14.0% to +1.8% -- delta_pct would
    # be a meaningless -112.9% (division by a negative prior value).
    change = format_headline_change("percent", delta=0.158, delta_pct=-1.129)
    assert change == "+15.8 pts"
    assert "-112" not in change


def test_format_headline_change_uses_relative_change_for_currency():
    change = format_headline_change("currency_eur", delta=6_873.24, delta_pct=0.0285)
    assert change == "+2.9%"


def _briefing(headline: tuple[HeadlineResult, ...], top_movers: tuple[MoverItem, ...]) -> Briefing:
    return Briefing(
        role_code="CEO",
        role_title="Chief Executive Officer",
        remit="Company-wide performance.",
        as_of_date="2025-12-31",
        week_start="2025-12-22",
        week_end="2025-12-28",
        prior_week_start="2025-12-15",
        prior_week_end="2025-12-21",
        headline=headline,
        decomposition=None,
        decomposition_label="country",
        decomposition_period_start=None,
        decomposition_period_end=None,
        top_movers=top_movers,
    )


def test_build_narrative_lead_matches_the_top_priority_mover():
    headline = (_headline(),)
    movers = (
        MoverItem(
            metric="net_sales",
            display_name="Net Sales",
            kind="opportunity",
            delta=6_873.24,
            delta_pct=0.0285,
            is_anomaly=False,
            priority_score=0.0285,
        ),
    )
    narrative = build_narrative(_briefing(headline, movers))
    assert "Net Sales" in narrative["lead"]
    assert "rose" in narrative["lead"]
    assert "+2.9%" in narrative["lead"]


def test_build_narrative_with_no_movers_does_not_crash():
    narrative = build_narrative(_briefing((), ()))
    assert narrative["lead"]
    assert narrative["bullets"] == []
