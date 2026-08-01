"""Covers the presentation layer's own logic -- endpoint wiring, the
row-level mart_procurement / core queries -- by hitting the real FastAPI app
against the built dev warehouse. Never asserts a metric *formula*: that's
bramvel_platform.semantic's job for the resolve()-backed numbers (see
bramvel_platform/semantic/tests/test_available_metrics_resolve.py's
test_otif_pct_matches_hand_sql for the EATP-010 fix), and the mart's own dbt
schema tests for the row-level ones. See EATP-008/EATP-009's tests/test_app.py
for the pattern this follows.
"""

from __future__ import annotations

import importlib

import pytest
from fastapi.testclient import TestClient

main = importlib.import_module("eatp010_app_main")


@pytest.fixture
def client(warehouse_built):
    with TestClient(main.app) as test_client:
        yield test_client


def test_spend_analysis_shape(client):
    r = client.get("/api/spend-analysis")
    assert r.status_code == 200
    body = r.json()
    for key in ("purchase_spend", "purchase_orders", "otif_pct", "supplier_concentration_pct"):
        assert key in body["kpis"]
    assert body["kpis"]["purchase_spend"] > 0
    assert 0 <= body["kpis"]["otif_pct"] <= 1

    node_names = {n["name"] for n in body["sankey"]["nodes"]}
    assert "Other suppliers" in node_names
    assert {"Distribution Centre", "Regional Warehouse"} <= node_names
    assert len(body["sankey"]["links"]) > 0
    # Every link must connect two declared nodes -- a dangling link would
    # silently vanish from the rendered Sankey instead of erroring.
    for link in body["sankey"]["links"]:
        assert link["source"] in node_names
        assert link["target"] in node_names

    assert len(body["by_category"]) > 0
    assert len(body["monthly_trend"]) == 60  # full history, 2021-01..2025-12


def test_supplier_scorecard_shape(client):
    r = client.get("/api/supplier-scorecard")
    assert r.status_code == 200
    body = r.json()
    # Acceptance criterion: "Supplier scorecard ranks all 2,840 active
    # suppliers" -- the mart's own grain, re-asserted at the API boundary.
    assert body["kpis"]["active_suppliers"] == 2840
    assert 0 < body["kpis"]["suppliers_with_orders"] <= 2840
    assert len(body["top_suppliers"]) > 0
    assert len(body["at_risk_suppliers"]) > 0
    # Top suppliers must actually outrank the at-risk ones, not just be two
    # arbitrary slices of the same list.
    assert body["top_suppliers"][0]["overall_rank"] < body["at_risk_suppliers"][0]["overall_rank"]
    for row in body["top_suppliers"] + body["at_risk_suppliers"]:
        assert row["overall_score"] is not None
    assert len(body["reliability_vs_price"]) > 0


def test_lead_times_shape(client):
    r = client.get("/api/lead-times")
    assert r.status_code == 200
    body = r.json()
    assert body["kpis"]["avg_lead_time_days"] > 0
    assert body["kpis"]["lead_time_variability"] > 0
    buckets = {row["bucket"] for row in body["distribution"]}
    assert buckets <= {"0-7", "8-14", "15-21", "22-30", "31-45", "45+"}
    assert sum(row["line_count"] for row in body["distribution"]) > 0
    assert len(body["variability_bubble"]) > 0
    assert len(body["slowest_suppliers"]) == 15
    # "Slowest" must actually be sorted descending, not an arbitrary cut.
    lead_times = [r["avg_lead_time_days"] for r in body["slowest_suppliers"]]
    assert lead_times == sorted(lead_times, reverse=True)


def test_price_and_concentration_shape(client):
    r = client.get("/api/price-and-concentration")
    assert r.status_code == 200
    body = r.json()
    assert 0 <= body["kpis"]["supplier_concentration_pct"] <= 1
    assert "actual_unit_cost" in body["kpis"]["purchase_price_variance_blocked_reason"]

    donut = body["concentration_donut"]
    assert any(row["name"] == "All other suppliers" for row in donut)
    assert len(donut) == 11  # top 10 + "All other suppliers"
    assert all(row["value"] >= 0 for row in donut)

    assert len(body["price_leaders"]) == 8
    assert len(body["price_laggards"]) == 8
    # Leaders are the cheapest (lowest price_index_pct), laggards the priciest.
    assert max(r["price_index_pct"] for r in body["price_leaders"]) <= min(
        r["price_index_pct"] for r in body["price_laggards"]
    )


def test_concurrent_requests_do_not_corrupt_shared_connection(client):
    """Regression guard for the shared-DuckDB-connection-across-threadpool-
    threads bug EATP-008 found and fixed (main.py uses .cursor() per call).
    """
    import concurrent.futures

    endpoints = [
        "/api/spend-analysis",
        "/api/supplier-scorecard",
        "/api/lead-times",
        "/api/price-and-concentration",
    ] * 3
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(endpoints)) as pool:
        responses = list(pool.map(client.get, endpoints))
    assert all(r.status_code == 200 for r in responses)
