"""Covers the presentation layer's own logic -- endpoint wiring, the
mart_customer / core queries, the Sankey/heatmap shaping -- by hitting the
real FastAPI app against the built dev warehouse. Never asserts a metric
*formula*: that's bramvel_platform.semantic's job for the resolve()-backed
numbers (bramvel_platform/semantic/tests), the mart's own dbt schema tests
for the row-level ones, and tests/test_clv.py for the CLV model. See
EATP-008/009/010/011's tests/test_app.py for the pattern this follows.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# app/main.py's own package is named plain `app` -- deliberately not put on
# sys.path (conftest.py only loads src/clv). Loaded here by file path
# instead, under a name unique to this project, mirroring EATP-006 and
# EATP-011's conftest.py.
_MAIN_PATH = Path(__file__).resolve().parents[1] / "app" / "main.py"
_spec = importlib.util.spec_from_file_location("eatp012_app_main", _MAIN_PATH)
main = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = main
_spec.loader.exec_module(main)


@pytest.fixture
def client(warehouse_built):
    with TestClient(main.app) as test_client:
        yield test_client


def test_base_health_shape(client):
    r = client.get("/api/base-health")
    assert r.status_code == 200
    body = r.json()
    for key in (
        "active_customers",
        "identification_rate_pct",
        "purchase_frequency",
        "average_customer_value",
        "median_recency_days",
    ):
        assert key in body["kpis"]
    assert body["kpis"]["active_customers"] > 0
    # Acceptance criterion: every customer metric excludes customer_key = -1
    # -- Active Customers, computed by the semantic layer, is > 0 and well
    # below total loyalty membership (dev scale 15,000), which it would not
    # be if -1 (every unidentified transaction) were counted as one customer.
    assert body["kpis"]["active_customers"] < 15_000
    # Acceptance criterion: identification rate is reported per store format.
    formats = {row["store_format"] for row in body["identification_by_format"]}
    assert formats == {"hyper", "market", "express"}
    for row in body["identification_by_format"]:
        assert 0 <= row["identification_rate_pct"] <= 1
    # Acceptance criterion: the report states store analysis covers only
    # 62% of transactions.
    assert body["coverage_note"]["parameter_pct"] == 0.62
    assert 0 <= body["coverage_note"]["measured_pct"] <= 1
    assert len(body["active_customers_trend"]) == 24


def test_retention_shape(client):
    r = client.get("/api/retention")
    assert r.status_code == 200
    body = r.json()
    assert 0 <= body["kpis"]["retention_rate_pct"] <= 1
    assert 0 <= body["kpis"]["churn_rate_pct"] <= 1
    assert abs(body["kpis"]["retention_rate_pct"] + body["kpis"]["churn_rate_pct"] - 1) < 1e-9
    # Acceptance criterion: cohort retention is computed on registration
    # month, not first purchase -- every cell carries a registration_quarter
    # and a months_since_registration, never a first-purchase-derived key.
    assert len(body["cohort_cells"]) > 0
    for cell in body["cohort_cells"]:
        assert "registration_quarter" in cell
        assert cell["months_since_registration"] <= 24
        assert cell["cohort_size"] >= cell["active_customers"]
    assert len(body["monthly_retention_trend"]) == 24


def test_value_shape(client):
    r = client.get("/api/value")
    assert r.status_code == 200
    body = r.json()
    k = body["kpis"]
    assert k["total_clv_eur"] > 0
    assert k["average_clv_eur"] > 0
    assert k["expected_lifespan_years"] > 0
    # CLV assumptions are stated (acceptance criterion).
    a = body["assumptions"]
    for key in (
        "churn_rate_pct",
        "expected_lifespan_years",
        "company_gross_margin_fallback",
        "min_lifespan_years",
        "max_lifespan_years",
    ):
        assert key in a
    assert a["min_lifespan_years"] <= a["expected_lifespan_years"] <= a["max_lifespan_years"]
    tier_names = {t["tier"] for t in body["tiers"]}
    assert tier_names == {"Inactive", "Bronze", "Silver", "Gold", "Platinum"}
    assert sum(t["customer_count"] for t in body["tiers"]) == 15_000
    assert len(body["top_customers"]) == 15
    clvs = [c["clv_eur"] for c in body["top_customers"]]
    assert clvs == sorted(clvs, reverse=True)


def test_channel_shape(client):
    r = client.get("/api/channel")
    assert r.status_code == 200
    body = r.json()
    node_names = {n["name"] for n in body["sankey"]["nodes"]}
    assert {"Registered: App", "Registered: Store", "Registered: Web"} <= node_names
    for link in body["sankey"]["links"]:
        assert link["source"] in node_names
        assert link["target"] in node_names
        assert link["value"] > 0


def test_concurrent_requests_do_not_corrupt_shared_connection(client):
    """Regression guard for the shared-DuckDB-connection-across-threadpool-
    threads bug EATP-008 found and fixed (main.py uses .cursor() per call).
    """
    import concurrent.futures

    endpoints = [
        "/api/base-health",
        "/api/retention",
        "/api/value",
        "/api/channel",
    ] * 3
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(endpoints)) as pool:
        responses = list(pool.map(client.get, endpoints))
    assert all(r.status_code == 200 for r in responses)
