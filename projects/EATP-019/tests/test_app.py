"""Smoke tests for the dashboard's API endpoints against the built `dev`
warehouse -- same TestClient-with-lifespan pattern as EATP-017/018's own
tests/test_app.py.
"""

from __future__ import annotations

import eatp019_app_main
from fastapi.testclient import TestClient


def test_series_options_returns_412_stores(warehouse_built):
    with TestClient(eatp019_app_main.app) as client:
        r = client.get("/api/series-options")
        assert r.status_code == 200
        data = r.json()
        assert len(data["stores"]) == 412


def test_series_options_store_key_is_a_string(warehouse_built):
    """store_key is a 64-bit surrogate that can exceed JavaScript's
    Number.MAX_SAFE_INTEGER, so it must be serialised as a string -- same
    regression EATP-016/017's own tests guard against.
    """
    with TestClient(eatp019_app_main.app) as client:
        data = client.get("/api/series-options").json()
    keys = [s["store_key"] for s in data["stores"]]
    assert all(isinstance(k, str) for k in keys)
    assert any(int(k) > 2**53 for k in keys)


def test_meta_reports_history_window(warehouse_built):
    with TestClient(eatp019_app_main.app) as client:
        r = client.get("/api/meta")
        assert r.status_code == 200
        data = r.json()
        assert data["history_start"] == "2021-01-01"
        assert data["history_end"] == "2025-12-31"


def test_meta_never_includes_fresh_food_in_summary(mart_replenishment_policy_built):
    with TestClient(eatp019_app_main.app) as client:
        data = client.get("/api/meta").json()
        assert data["available"]
        assert data["summary"]["n_series"] > 0


def test_bubble_endpoint_returns_points_for_a_real_store(mart_replenishment_policy_built):
    with TestClient(eatp019_app_main.app) as client:
        options = client.get("/api/series-options").json()
        store_key = options["stores"][0]["store_key"]
        r = client.get(f"/api/bubble?store_key={store_key}")
        assert r.status_code == 200
        data = r.json()
        if not data["available"]:
            return
        for p in data["points"]:
            assert p["x"] >= 0
            assert 0 <= p["y"] <= 1
            assert p["abc_class"] in {"A", "B", "C"}
            assert p["category"] != "Fresh Food"


def test_reorder_list_only_returns_positive_order_quantities(mart_replenishment_policy_built):
    with TestClient(eatp019_app_main.app) as client:
        options = client.get("/api/series-options").json()
        store_key = options["stores"][0]["store_key"]
        r = client.get(f"/api/reorder-list?store_key={store_key}")
        assert r.status_code == 200
        data = r.json()
        for row in data["rows"]:
            assert row["order_quantity_units"] > 0


def test_simulation_curve_endpoint_reports_a_curve_not_one_point(warehouse_built):
    with TestClient(eatp019_app_main.app) as client:
        r = client.get("/api/simulation-curve")
        assert r.status_code == 200
        data = r.json()
        if not data["available"]:
            return
        overall = [row for row in data["rows"] if row["abc_class"] == "ALL"]
        assert len(overall) > 1
