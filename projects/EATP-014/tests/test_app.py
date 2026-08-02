"""Covers the presentation layer's own logic -- endpoint wiring, the
mart_finance / mart_inventory / core queries, the alert-evaluation function
-- by hitting the real FastAPI app against the built dev warehouse. Never
asserts a metric *formula*: that's bramvel_platform.semantic's job for the
resolve()-backed numbers, and the mart's own dbt schema tests for the
row-level ones. See EATP-008/009/010/011/012/013's tests/test_app.py for the
pattern this follows.
"""

from __future__ import annotations

import importlib

import pytest
from fastapi.testclient import TestClient

main = importlib.import_module("eatp014_app_main")


@pytest.fixture
def client(warehouse_built):
    with TestClient(main.app) as test_client:
        yield test_client


EXEC_SUMMARY_KPIS = (
    "net_sales",
    "sales_growth_pct",
    "gross_margin_pct",
    "ebitda",
    "ebitda_margin_pct",
    "operating_expenses",
    "transactions",
    "average_ticket",
    "inventory_turnover",
    "days_of_inventory",
    "stockout_rate_pct",
    "like_for_like_sales_pct",
)


def test_executive_summary_has_twelve_headline_metrics(client):
    r = client.get("/api/executive-summary")
    assert r.status_code == 200
    body = r.json()
    k = body["kpis"]
    # Charter acceptance criterion: "Executive summary page with the twelve
    # headline metrics."
    assert len(EXEC_SUMMARY_KPIS) == 12
    for key in EXEC_SUMMARY_KPIS:
        assert key in k, key
    assert k["net_sales"] > 0
    assert isinstance(body["alerts"], list)
    assert "grain" in body["inventory_grain_note"].lower()
    assert len(body["monthly_trend"]) == 60  # 2021-01 .. 2025-12


def test_executive_summary_matches_sales_intelligence_domain_report(client):
    """Acceptance criterion: "Every number matches its domain report
    exactly" -- reconciles this dashboard's net_sales against the same
    resolve() call EATP-008's own /api/executive-summary makes (both call
    the identical semantic-layer function; this pins down that this
    project's endpoint doesn't add a different period or filter by mistake).
    """
    from bramvel_platform.semantic.engine.builder import QueryRequest
    from bramvel_platform.semantic.engine.resolver import resolve

    r = client.get("/api/executive-summary")
    body = r.json()

    con = main._state["con"].cursor()
    registry = main._state["registry"]
    request = QueryRequest(
        metric="net_sales",
        dimensions=[],
        filters={},
        period_start="2025-01-01",
        period_end="2025-12-31",
    )
    expected = resolve(con, request, registry)[0]["net_sales"]
    assert body["kpis"]["net_sales"] == pytest.approx(expected)


def test_ceo_view_shape(client):
    r = client.get("/api/ceo")
    assert r.status_code == 200
    body = r.json()
    for key in (
        "net_sales",
        "sales_growth_pct",
        "gross_margin_pct",
        "ebitda_margin_pct",
        "inventory_turnover",
    ):
        assert key in body["kpis"]
    assert len(body["annual_trend"]) == 5  # 2021..2025
    assert {r["country"] for r in body["by_country"]} == set(main.COUNTRIES)
    assert len(body["drill_through"]) > 0


def test_cfo_view_waterfall_reconciles(client):
    r = client.get("/api/cfo")
    assert r.status_code == 200
    body = r.json()
    for key in (
        "revenue",
        "ebitda",
        "ebitda_margin_pct",
        "operating_expenses",
        "days_payable_outstanding",
    ):
        assert key in body["kpis"]
    wf = {row["name"]: row["value"] for row in body["waterfall"]}
    assert wf["Revenue"] - wf["COGS"] == pytest.approx(wf["Gross Profit"], abs=0.01)
    assert wf["Gross Profit"] - wf["Operating Expenses"] == pytest.approx(wf["EBITDA"], abs=0.01)
    assert len(body["monthly_trend"]) == 60


def test_cco_view_shape(client):
    r = client.get("/api/cco")
    assert r.status_code == 200
    body = r.json()
    for key in (
        "net_sales",
        "sales_growth_pct",
        "average_ticket",
        "units_sold",
        "like_for_like_sales_pct",
    ):
        assert key in body["kpis"]
    assert len(body["by_country"]) == len(main.COUNTRIES)


def test_coo_view_shape(client):
    r = client.get("/api/coo")
    assert r.status_code == 200
    body = r.json()
    for key in (
        "gross_margin_pct",
        "ebitda_margin_pct",
        "sell_through_pct",
        "operating_expenses",
        "like_for_like_sales_pct",
    ):
        assert key in body["kpis"]
    assert len(body["margin_trend"]) == 12
    groups = {r["department_group"] for r in body["opex_by_department_group"]}
    assert groups == set(main.DEPARTMENT_GROUPS)


def test_csco_view_shape(client):
    r = client.get("/api/csco")
    assert r.status_code == 200
    body = r.json()
    for key in (
        "inventory_turnover",
        "days_of_inventory",
        "stockout_rate_pct",
        "in_stock_rate_pct",
        "excess_inventory_value",
    ):
        assert key in body["kpis"]
    assert len(body["monthly_trend"]) == 12
    assert len(body["excess_by_country"]) > 0
    assert "grain" in body["inventory_grain_note"].lower()


def test_comparison_view_covers_every_country_and_business_unit(client):
    r = client.get("/api/comparison")
    assert r.status_code == 200
    body = r.json()
    assert {row["country"] for row in body["by_country"]} == set(main.COUNTRIES)
    groups = {row["department_group"] for row in body["by_business_unit"]}
    assert groups == set(main.DEPARTMENT_GROUPS)
    assert "business unit" in body["business_unit_note"].lower()
    # Country-level Inventory Turnover / Stockout Rate % structurally exclude
    # warehouse-held stock (store.country_code never reaches a warehouse row)
    # -- a materially different, narrower measurement than the company-wide
    # figures shown elsewhere in this app, not a smaller sample of the same
    # one (verified: warehouse rows carry ~47% stockout vs ~1% at stores).
    # Documented rather than silently presented as directly comparable.
    assert "warehouse" in body["by_country_inventory_note"].lower()
    assert "store" in body["by_country_inventory_note"].lower()


class TestEvaluateAlerts:
    """_evaluate_alerts is a pure function -- exercised directly with
    synthetic inputs because the real FY2025 dev-scale figures currently
    breach none of these thresholds (verified: see
    test_executive_summary_has_no_active_alerts_at_current_scale below).
    This is how the mechanism itself is proven to work.
    """

    def test_no_alerts_when_everything_on_benchmark(self):
        alerts = main._evaluate_alerts(
            {
                "gross_margin_pct": 0.248,
                "ebitda_margin_pct": 0.069,
                "shrinkage_pct": 0.016,
                "sales_growth_pct": 0.05,
                "like_for_like_sales_pct": 0.02,
                "ebitda": 1.0,
            }
        )
        assert alerts == []

    def test_gross_margin_below_tolerance_fires_warning(self):
        alerts = main._evaluate_alerts({"gross_margin_pct": 0.20})
        assert len(alerts) == 1
        assert alerts[0]["severity"] == "warning"
        assert alerts[0]["metric"] == "gross_margin_pct"

    def test_shrinkage_above_tolerance_fires_negative(self):
        alerts = main._evaluate_alerts({"shrinkage_pct": 0.03})
        assert len(alerts) == 1
        assert alerts[0]["severity"] == "negative"

    def test_negative_growth_fires_without_a_benchmark(self):
        alerts = main._evaluate_alerts({"sales_growth_pct": -0.01})
        assert len(alerts) == 1
        assert alerts[0]["metric"] == "sales_growth_pct"

    def test_negative_ebitda_fires(self):
        alerts = main._evaluate_alerts({"ebitda": -1.0})
        assert len(alerts) == 1
        assert alerts[0]["metric"] == "ebitda"

    def test_missing_inputs_are_silently_skipped_not_errors(self):
        assert main._evaluate_alerts({}) == []


def test_executive_summary_has_no_active_alerts_at_current_scale(client):
    """Documents the current, legitimate state (see module docstring): at
    FY2025 dev-scale, every benchmark-comparable ratio is at or above target,
    so the banner is empty. Not a dead code path -- TestEvaluateAlerts above
    proves the mechanism fires correctly when a threshold actually breaches.
    """
    r = client.get("/api/executive-summary")
    assert r.json()["alerts"] == []


def test_concurrent_requests_do_not_corrupt_shared_connection(client):
    """Regression guard for the shared-DuckDB-connection-across-threadpool-
    threads bug EATP-008 found and fixed (main.py uses .cursor() per call).
    """
    import concurrent.futures

    endpoints = [
        "/api/executive-summary",
        "/api/ceo",
        "/api/cfo",
        "/api/cco",
        "/api/coo",
        "/api/csco",
        "/api/comparison",
    ] * 2
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(endpoints)) as pool:
        responses = list(pool.map(client.get, endpoints))
    assert all(r.status_code == 200 for r in responses)
