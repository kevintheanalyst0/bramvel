"""Unit tests for src/briefing/llm.py's `validate_against_facts` -- the
guardrail that enforces the charter's "Briefings contain only numbers
sourced from the semantic layer" even in live mode, where the model writes
the sentences. No API call: these construct a synthetic `Briefing` and test
the pure validation function directly.
"""

from __future__ import annotations

from eatp023_src.anomaly.detector import AnomalyResult
from eatp023_src.briefing.generator import Briefing, HeadlineResult
from eatp023_src.briefing.llm import validate_against_facts

NO_ANOMALY = AnomalyResult(
    current_value=0.0, baseline_median=0.0, modified_z=0.1, is_anomaly=False, history_weeks=12
)


def _headline() -> HeadlineResult:
    return HeadlineResult(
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


def _briefing() -> Briefing:
    return Briefing(
        role_code="CEO",
        role_title="Chief Executive Officer",
        remit="Company-wide performance.",
        as_of_date="2025-12-31",
        week_start="2025-12-22",
        week_end="2025-12-28",
        prior_week_start="2025-12-15",
        prior_week_end="2025-12-21",
        headline=(_headline(),),
        decomposition=None,
        decomposition_label="country",
        decomposition_period_start=None,
        decomposition_period_end=None,
        top_movers=(),
    )


def test_text_using_only_source_numbers_validates():
    text = "Net Sales rose 2.8% to €248,359 in the week of Dec 22-28, up from €241,486."
    assert validate_against_facts(text, _briefing()) is True


def test_text_with_a_rounded_number_still_validates():
    text = "Net Sales grew about 2.9 percent to roughly €248,000."
    assert validate_against_facts(text, _briefing()) is True


def test_text_with_an_invented_number_is_rejected():
    text = "Net Sales rose 47.3% to €900,000, a record quarter."
    assert validate_against_facts(text, _briefing()) is False


def test_text_with_no_numbers_at_all_is_rejected_as_uninformative():
    # An empty allowed-numbers set (no headline at all) never validates --
    # exercised via a briefing with no headline metrics.
    empty_briefing = Briefing(
        role_code="CEO",
        role_title="Chief Executive Officer",
        remit="x",
        as_of_date="2025-12-31",
        week_start="2025-12-22",
        week_end="2025-12-28",
        prior_week_start="2025-12-15",
        prior_week_end="2025-12-21",
        headline=(),
        decomposition=None,
        decomposition_label="country",
        decomposition_period_start=None,
        decomposition_period_end=None,
        top_movers=(),
    )
    assert validate_against_facts("Nothing changed.", empty_briefing) is False
