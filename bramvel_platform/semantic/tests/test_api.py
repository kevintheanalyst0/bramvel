"""Acceptance criterion: "API responds in under 2 seconds for a typical
query at dev scale."
"""

import time

import pytest
from fastapi.testclient import TestClient

from bramvel_platform.semantic.api.app import app


@pytest.fixture
def client(con):  # depends on `con` only to trigger the warehouse-availability skip
    with TestClient(app) as test_client:
        yield test_client


def test_list_metrics_returns_every_registry_entry(client, registry):
    response = client.get("/metrics")
    assert response.status_code == 200
    assert len(response.json()) == len(registry)


def test_list_metrics_filters_by_status(client, registry):
    response = client.get("/metrics", params={"status": "blocked"})
    assert response.status_code == 200
    blocked_names = {m["name"] for m in response.json()}
    assert blocked_names == {name for name, m in registry.items() if not m.is_available}
    assert all(m["blocked_reason"] for m in response.json())


def test_list_dimensions_returns_all_twelve_conformed_dimensions(client):
    response = client.get("/dimensions")
    assert response.status_code == 200
    assert len(response.json()) == 12


def test_query_happy_path_responds_under_two_seconds(client):
    start = time.monotonic()
    response = client.post(
        "/query", json={"metric": "gross_margin_pct", "dimensions": ["store.country_code"]}
    )
    elapsed = time.monotonic() - start

    assert response.status_code == 200
    assert elapsed < 2.0
    assert len(response.json()["rows"]) > 0


def test_query_unknown_metric_is_404(client):
    response = client.post("/query", json={"metric": "not_a_real_metric"})
    assert response.status_code == 404


def test_query_blocked_metric_is_409(client):
    response = client.post("/query", json={"metric": "sales_per_sqm"})
    assert response.status_code == 409
    assert "selling_area_sqm" in response.json()["detail"]


def test_query_semi_additive_explicit_sum_is_422(client):
    response = client.post(
        "/query",
        json={
            "metric": "on_hand_units",
            "period_start": "2025-01-01",
            "period_end": "2025-12-01",
            "time_semantics": "sum",
        },
    )
    assert response.status_code == 422
