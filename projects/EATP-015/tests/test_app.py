"""Covers the presentation layer's own logic -- endpoint wiring, the
row-level mart_operations / core queries -- by hitting the real FastAPI app
against the built dev warehouse. Never asserts a metric *formula*: that's
bramvel_platform.semantic's job for the resolve()-backed numbers, and the
mart's own dbt schema tests for the row-level ones. See EATP-008/009/010's
tests/test_app.py for the pattern this follows.
"""

from __future__ import annotations

import importlib

import pytest
from fastapi.testclient import TestClient

main = importlib.import_module("eatp015_app_main")


@pytest.fixture
def client(warehouse_built):
    with TestClient(main.app) as test_client:
        yield test_client


def test_network_performance_shape(client):
    r = client.get("/api/network-performance")
    assert r.status_code == 200
    body = r.json()
    k = body["kpis"]
    for key in ("shipments", "on_time_delivery_pct", "perfect_order_rate_pct", "cost_per_shipment"):
        assert key in k
    assert k["shipments"] > 0
    assert 0 <= k["on_time_delivery_pct"] <= 1
    assert 0 <= k["perfect_order_rate_pct"] <= 1
    # Acceptance criterion: perfect order requires on time AND complete AND
    # undamaged, all on the same delivery -- it can never exceed on-time
    # alone.
    assert k["perfect_order_rate_pct"] <= k["on_time_delivery_pct"]

    assert len(body["monthly_trend"]) == 60  # full history, 2021-01..2025-12
    assert len(body["by_warehouse"]) > 0
    for row in body["by_warehouse"]:
        assert 0 <= row["on_time_pct"] <= 1
        assert 0 <= row["perfect_order_pct"] <= 1

    assert len(body["transit_by_carrier"]) == 6
    assert len(body["partial_tracking_carriers"]) == 2
    full_tracking_flags = {c["full_tracking"] for c in body["transit_by_carrier"]}
    assert full_tracking_flags == {True, False}


def test_service_levels_shape(client):
    r = client.get("/api/service-levels")
    assert r.status_code == 200
    body = r.json()
    k = body["kpis"]
    assert k["dc_to_store_shipments"] > 0
    assert 0 <= k["dc_to_store_on_time_pct"] <= 1
    assert 0 <= k["dc_to_store_perfect_order_pct"] <= 1

    heatmap = body["heatmap"]
    assert len(heatmap["warehouses"]) > 0
    assert len(heatmap["months"]) > 0
    assert len(heatmap["cells"]) > 0
    for month_idx, warehouse_idx, pct in heatmap["cells"]:
        assert 0 <= month_idx < len(heatmap["months"])
        assert 0 <= warehouse_idx < len(heatmap["warehouses"])
        assert 0 <= pct <= 100

    assert len(body["throughput_by_warehouse"]) > 0
    for row in body["throughput_by_warehouse"]:
        assert row["shipment_count"] > 0
        assert row["weight_kg"] > 0


def test_customer_service_shape(client):
    r = client.get("/api/customer-service")
    assert r.status_code == 200
    body = r.json()
    k = body["kpis"]
    assert k["cases"] > 0
    assert 0 <= k["first_contact_resolution_pct"] <= 1
    assert k["average_resolution_time"] > 0
    assert k["cases_per_1000_transactions"] > 0

    assert len(body["month_labels"]) == 60
    assert len(body["volume_by_type"]) > 0
    for series in body["volume_by_type"]:
        assert len(series["data"]) == len(body["month_labels"])

    assert len(body["channel_mix"]) > 0
    assert "understated" in body["in_store_understated_note"]


def test_incident_impact_shape(client):
    r = client.get("/api/incident-impact")
    assert r.status_code == 200
    body = r.json()
    k = body["kpis"]
    assert 0 <= k["perfect_order_rate_pct"] <= 1
    assert k["cases"] > 0
    assert k["failed_shipments"] > 0
    assert 0 <= k["reopened_case_pct"] <= 1

    assert len(body["perfect_order_trend"]) == 60
    assert len(body["case_volume_trend"]) == 60
    assert len(body["failure_vs_sales"]) > 0
    for row in body["failure_vs_sales"]:
        assert 0 <= row["perfect_order_pct"] <= 1
        assert row["avg_monthly_net_sales_eur"] >= 0


def test_concurrent_requests_do_not_corrupt_shared_connection(client):
    """Regression guard for the shared-DuckDB-connection-across-threadpool-
    threads bug EATP-008 found and fixed (main.py uses .cursor() per call).
    """
    import concurrent.futures

    endpoints = [
        "/api/network-performance",
        "/api/service-levels",
        "/api/customer-service",
        "/api/incident-impact",
    ] * 3
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(endpoints)) as pool:
        responses = list(pool.map(client.get, endpoints))
    assert all(r.status_code == 200 for r in responses)
