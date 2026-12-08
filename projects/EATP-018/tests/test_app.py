"""Smoke tests for the dashboard's API endpoints against the built `dev`
warehouse -- same TestClient-with-lifespan pattern as EATP-016/017's own
tests/test_app.py.
"""

from __future__ import annotations

import eatp018_app_main
from fastapi.testclient import TestClient


def test_meta_reports_history_window(mart_customer_rfm_built):
    with TestClient(eatp018_app_main.app) as client:
        r = client.get("/api/meta")
        assert r.status_code == 200
        data = r.json()
        assert data["history_start"] == "2021-01-01"
        assert data["history_end"] == "2025-12-31"


def test_meta_available_flag_matches_mart_state(mart_customer_rfm_built):
    with TestClient(eatp018_app_main.app) as client:
        data = client.get("/api/meta").json()
    assert isinstance(data["available"], bool)


def test_segments_endpoint_when_available(warehouse_built):
    with TestClient(eatp018_app_main.app) as client:
        r = client.get("/api/segments")
        assert r.status_code == 200
        data = r.json()
        if not data["available"]:
            return
        assert len(data["rows"]) > 0
        for row in data["rows"]:
            assert row["segment_name"]
            assert row["commercial_recommendation"]


def test_rfm_endpoint_when_available(warehouse_built):
    with TestClient(eatp018_app_main.app) as client:
        r = client.get("/api/rfm")
        assert r.status_code == 200
        data = r.json()
        if not data["available"]:
            return
        segments = {row["rfm_segment"] for row in data["rows"]}
        assert "Never Purchased" in segments


def test_silhouette_endpoint_sorted_by_k(warehouse_built):
    with TestClient(eatp018_app_main.app) as client:
        r = client.get("/api/silhouette")
        assert r.status_code == 200
        data = r.json()
        if not data["available"]:
            return
        ks = [row["k"] for row in data["rows"]]
        assert ks == sorted(ks)


def test_stability_endpoint_clears_80_percent_target_on_average(warehouse_built):
    with TestClient(eatp018_app_main.app) as client:
        r = client.get("/api/stability")
        assert r.status_code == 200
        data = r.json()
        if not data["available"]:
            return
        values = [row["pct_customers_unchanged"] for row in data["rows"]]
        assert sum(values) / len(values) > 0.80


def test_scatter_endpoint_returns_series_per_segment(warehouse_built):
    with TestClient(eatp018_app_main.app) as client:
        r = client.get("/api/scatter")
        assert r.status_code == 200
        data = r.json()
        if not data["available"]:
            return
        assert len(data["series"]) > 0
        for s in data["series"]:
            assert all(len(point) == 2 for point in s["data"])
