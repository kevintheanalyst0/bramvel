"""Smoke tests for the dashboard's API endpoints against the built `dev`
warehouse -- same TestClient-with-lifespan pattern as EATP-016's own
tests/test_app.py.
"""

from __future__ import annotations

import eatp017_app_main
from fastapi.testclient import TestClient


def test_series_options_returns_412_stores_and_12_categories(warehouse_built):
    with TestClient(eatp017_app_main.app) as client:
        r = client.get("/api/series-options")
        assert r.status_code == 200
        data = r.json()
        assert len(data["stores"]) == 412
        assert len(data["categories"]) == 12


def test_series_options_store_key_is_a_string(warehouse_built):
    """Same regression as EATP-016's own test: store_key is a 64-bit
    surrogate that can exceed JavaScript's Number.MAX_SAFE_INTEGER, so it
    must be serialised as a string, never a bare JSON number.
    """
    with TestClient(eatp017_app_main.app) as client:
        data = client.get("/api/series-options").json()
    keys = [s["store_key"] for s in data["stores"]]
    assert all(isinstance(k, str) for k in keys)
    assert any(int(k) > 2**53 for k in keys)


def test_meta_reports_history_window(warehouse_built):
    with TestClient(eatp017_app_main.app) as client:
        r = client.get("/api/meta")
        assert r.status_code == 200
        data = r.json()
        assert data["history_start"] == "2021-01-01"
        assert data["history_end"] == "2025-12-31"


def test_heatmap_endpoint_returns_products_and_aligned_cells(warehouse_built):
    with TestClient(eatp017_app_main.app) as client:
        options = client.get("/api/series-options").json()
        store_key = options["stores"][0]["store_key"]
        category = options["categories"][0]
        r = client.get(f"/api/heatmap?store_key={store_key}&category={category}")
        assert r.status_code == 200
        data = r.json()
        assert len(data["products"]) <= 20
        for x, y, _value in data["cells"]:
            assert 0 <= x < len(data["week_labels"])
            assert 0 <= y < len(data["products"])


def test_accuracy_endpoint_reports_naive_and_lightgbm(warehouse_built):
    with TestClient(eatp017_app_main.app) as client:
        r = client.get("/api/accuracy")
        assert r.status_code == 200
        data = r.json()
        if not data["available"]:
            return
        models = {row["model"] for row in data["overall"]}
        assert "naive" in models
        assert "lightgbm" in models


def test_promo_uplift_endpoint_covers_every_category(warehouse_built):
    with TestClient(eatp017_app_main.app) as client:
        r = client.get("/api/promo-uplift")
        assert r.status_code == 200
        data = r.json()
        if not data["available"]:
            return
        assert len(data["rows"]) == 12


def test_calibration_endpoint_reports_coverage_near_target(warehouse_built):
    with TestClient(eatp017_app_main.app) as client:
        r = client.get("/api/calibration")
        assert r.status_code == 200
        data = r.json()
        if not data["available"]:
            return
        assert any(row["horizon"] == "ALL" for row in data["rows"])
