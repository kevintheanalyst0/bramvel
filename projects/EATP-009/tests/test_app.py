"""Covers the presentation layer's own logic -- endpoint wiring, dimension
alias parsing, the row-level mart_inventory queries -- by hitting the real
FastAPI app against the built dev warehouse. Never asserts a metric
*formula*: that's bramvel_platform/semantic's job for the resolve()-backed
numbers, and the mart's own dbt schema tests + reconciliation tests for the
row-level ones. See EATP-008/tests/test_app.py for the pattern this follows.
"""

from __future__ import annotations

import importlib

import pytest
from fastapi.testclient import TestClient

main = importlib.import_module("eatp009_app_main")


@pytest.fixture
def client(warehouse_built):
    with TestClient(main.app) as test_client:
        yield test_client


def test_network_position_shape(client):
    r = client.get("/api/network-position")
    assert r.status_code == 200
    body = r.json()
    for key in (
        "on_hand_units",
        "inventory_value",
        "inventory_turnover",
        "days_of_inventory",
        "in_stock_rate_pct",
    ):
        assert key in body["kpis"]
    assert body["kpis"]["inventory_value"] > 0
    assert len(body["heatmap"]) > 0
    assert {row["country_code"] for row in body["heatmap"]} <= {
        "ES",
        "PT",
        "FR",
        "MX",
        "CO",
        "CL",
    }
    assert len(body["by_country"]) > 0


def test_availability_shape(client):
    r = client.get("/api/availability")
    assert r.status_code == 200
    body = r.json()
    assert 0 <= body["kpis"]["stockout_rate_pct"] <= 1
    assert 0 <= body["kpis"]["in_stock_rate_pct"] <= 1
    assert abs(body["kpis"]["stockout_rate_pct"] + body["kpis"]["in_stock_rate_pct"] - 1) < 1e-9
    assert len(body["monthly_trend"]) == 60  # full history, 2021-01..2025-12
    assert {row["format"] for row in body["by_format"]} == {"hyper", "market", "express"}


def test_excess_and_slow_movers_shape(client):
    r = client.get("/api/excess-and-slow-movers")
    assert r.status_code == 200
    body = r.json()
    assert body["kpis"]["excess_inventory_value"] >= 0
    buckets = {row["bucket"] for row in body["aging_buckets"]}
    assert buckets <= {"0-30", "30-60", "60-90", "90-180", "180+", "no_sales_data"}
    assert {row["abc_class"] for row in body["abc_summary"]} == {"A", "B", "C"}
    assert len(body["slow_movers"]) <= 15
    assert all(row["days_of_supply"] > 90 for row in body["slow_movers"])


def test_shrinkage_shape(client):
    r = client.get("/api/shrinkage")
    assert r.status_code == 200
    body = r.json()
    assert body["kpis"]["shrinkage_pct"] >= 0
    assert len(body["monthly_trend"]) == 60  # 5 years x 12 months, 2021-01..2025-12
    assert len(body["by_country"]) > 0


def test_concurrent_requests_do_not_corrupt_shared_connection(client):
    """Regression guard for the shared-DuckDB-connection-across-threadpool-
    threads bug EATP-008 found and fixed (main.py uses .cursor() per call).
    """
    import concurrent.futures

    endpoints = [
        "/api/network-position",
        "/api/availability",
        "/api/excess-and-slow-movers",
        "/api/shrinkage",
    ] * 3
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(endpoints)) as pool:
        responses = list(pool.map(client.get, endpoints))
    assert all(r.status_code == 200 for r in responses)
