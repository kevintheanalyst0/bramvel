"""Covers the presentation layer's own logic -- endpoint wiring, the
mart_hr / core queries, the org-chart/cohort shaping -- by hitting the real
FastAPI app against the built dev warehouse. Never asserts a metric
*formula*: that's bramvel_platform.semantic's job for the resolve()-backed
numbers (bramvel_platform/semantic/tests, including the turnover_rate_pct
regression guard this project's KPI call surfaced), and the mart's own dbt
schema tests for the row-level ones. See EATP-008/009/010/011/012's
tests/test_app.py for the pattern this follows.
"""

from __future__ import annotations

import importlib

import pytest
from fastapi.testclient import TestClient

main = importlib.import_module("eatp013_app_main")


@pytest.fixture
def client(warehouse_built):
    with TestClient(main.app) as test_client:
        yield test_client


def _no_individual_identifiers(obj) -> bool:
    """Recursively checks a JSON-decoded response for anything that would
    expose an individual employee -- acceptance criterion: "No metric
    exposes individual compensation below department-month aggregate."
    Every payload in this app is aggregated (department, country, cohort,
    tenure bucket), so no employee_id / employee_name / per-employee salary
    key should ever appear.
    """
    banned = {"employee_id", "employee_name", "employee_key"}
    if isinstance(obj, dict):
        if banned & obj.keys():
            return False
        return all(_no_individual_identifiers(v) for v in obj.values())
    if isinstance(obj, list):
        return all(_no_individual_identifiers(v) for v in obj)
    return True


def test_headcount_cost_shape(client):
    r = client.get("/api/headcount-cost")
    assert r.status_code == 200
    body = r.json()
    k = body["kpis"]
    for key in (
        "headcount",
        "total_labour_cost_eur",
        "seasonal_headcount",
        "department_count",
        "average_tenure_years",
    ):
        assert key in k
    assert k["headcount"] > 0
    assert k["department_count"] == 180  # docs/business/parameters.md: fixed cardinality

    trend = body["headcount_trend"]
    assert len(trend) == 12
    # Acceptance criterion: seasonal December inflation is visible.
    by_month = {t["month_end"][:7]: t for t in trend}
    assert by_month["2025-12"]["seasonal"] > 0
    assert by_month["2025-11"]["seasonal"] > 0
    assert by_month["2025-06"]["seasonal"] == 0
    assert "seasonal" in body["seasonal_note"].lower()

    groups = {r["department_group"] for r in body["headcount_by_group"]}
    assert groups == {"corporate", "distribution_centre", "regional_warehouse", "store_operations"}
    assert sum(r["headcount"] for r in body["headcount_by_group"]) == k["headcount"]

    assert len(body["org_chart"]) > 0
    assert _no_individual_identifiers(body)


def test_turnover_shape(client):
    r = client.get("/api/turnover")
    assert r.status_code == 200
    body = r.json()
    k = body["kpis"]
    # Sane annualised rate -- not the old understated figure, not an
    # obviously-wrong multiple.
    assert 0 < k["turnover_rate_pct_fy2025"] < 2
    assert k["leavers_fy2025"] == (
        k["seasonal_contract_end_leavers_fy2025"] + k["other_leavers_fy2025"]
    )
    # Acceptance criterion: turnover is annualised and the period is always stated.
    assert "annualised" in body["period_note"].lower()
    assert "fy2025" in body["period_note"].lower()

    assert len(body["monthly_trend"]) == 12
    groups = {r["department_group"] for r in body["by_department_group"]}
    assert groups == {"corporate", "distribution_centre", "regional_warehouse", "store_operations"}

    # The note explains why voluntary/involuntary can't be split -- it
    # doesn't just silently omit it (bramvel_platform/semantic/registry/hr.yaml).
    assert "separation-reason" in body["leaver_mix_note"].lower()
    assert len(body["leaver_mix"]) == 12
    assert _no_individual_identifiers(body)


def test_tenure_productivity_shape(client):
    r = client.get("/api/tenure-productivity")
    assert r.status_code == 200
    body = r.json()
    k = body["kpis"]
    assert k["average_tenure_years"] > 0
    # Acceptance criterion: Sales per FTE covers store operations only, and says so.
    assert k["sales_per_fte"] is None
    assert "not available" in body["sales_per_fte_note"].lower()
    assert "full-time equivalent" in body["sales_per_fte_note"].lower()

    # Labour Cost Ratio % is store-ops scoped and in a sane range (a
    # company should not be spending more on store labour than it makes in
    # store sales).
    assert 0 < k["labour_cost_ratio_pct_store_ops_fy2025"] < 0.5
    assert "store operations" in body["labour_cost_ratio_note"].lower()

    groups = {r["department_group"] for r in body["average_tenure_by_group"]}
    assert groups == {"corporate", "distribution_centre", "regional_warehouse", "store_operations"}

    assert body["tenure_bucket_order"] == [
        "< 1 year",
        "1-2 years",
        "2-3 years",
        "3-5 years",
        "5+ years",
    ]
    assert len(body["tenure_distribution"]) > 0

    cohort_types = {r["cohort_type"] for r in body["cohort_survival"]}
    assert cohort_types == {"Seasonal contracts", "Full-time / part-time"}
    for row in body["cohort_survival"]:
        assert 0 <= row["survival_pct"] <= 1
    # Seasonal contracts should have collapsed to near-zero survival by
    # month 3 (contracts end in January, ~2 months after a November hire).
    seasonal_month_3 = next(
        r
        for r in body["cohort_survival"]
        if r["cohort_type"] == "Seasonal contracts" and r["months_since_hire"] == 3
    )
    assert seasonal_month_3["survival_pct"] < 0.1

    assert len(body["labour_cost_ratio_trend"]) > 0
    assert _no_individual_identifiers(body)


def test_concurrent_requests_do_not_corrupt_shared_connection(client):
    """Regression guard for the shared-DuckDB-connection-across-threadpool-
    threads bug EATP-008 found and fixed (main.py uses .cursor() per call).
    """
    import concurrent.futures

    endpoints = [
        "/api/headcount-cost",
        "/api/turnover",
        "/api/tenure-productivity",
    ] * 3
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(endpoints)) as pool:
        responses = list(pool.map(client.get, endpoints))
    assert all(r.status_code == 200 for r in responses)
