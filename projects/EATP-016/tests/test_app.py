"""Smoke tests for the dashboard's API endpoints against the built `dev`
warehouse -- same TestClient-with-lifespan pattern as EATP-008..015's own
tests/test_app.py.
"""

from __future__ import annotations

from datetime import date
from itertools import pairwise

import eatp016_app_main
from fastapi.testclient import TestClient


def test_series_options_returns_412_stores_and_12_categories(warehouse_built):
    with TestClient(eatp016_app_main.app) as client:
        r = client.get("/api/series-options")
        assert r.status_code == 200
        data = r.json()
        assert len(data["stores"]) == 412
        assert len(data["categories"]) == 12


def test_series_options_store_key_is_a_string(warehouse_built):
    """Regression test: store_key is a 64-bit surrogate that regularly
    exceeds JavaScript's Number.MAX_SAFE_INTEGER. Serialised as a bare JSON
    number, the browser's own JSON.parse silently rounds it before it ever
    reaches the <option value> -- every subsequent /api/forecast lookup for
    that store then misses (wrong key), and the dashboard renders empty
    KPIs and an empty chart with no error anywhere. Caught by comparing the
    API response against DuckDB's own int64 value, not by trusting FastAPI
    round-tripped it correctly.
    """
    with TestClient(eatp016_app_main.app) as client:
        data = client.get("/api/series-options").json()
    keys = [s["store_key"] for s in data["stores"]]
    assert all(isinstance(k, str) for k in keys)
    # At least one real key must exceed 2**53 for this to be a meaningful
    # regression test, not a tautology -- confirmed true for this
    # warehouse's actual hash-based surrogate keys.
    assert any(int(k) > 2**53 for k in keys)


def test_meta_reports_history_window(warehouse_built):
    with TestClient(eatp016_app_main.app) as client:
        r = client.get("/api/meta")
        assert r.status_code == 200
        data = r.json()
        assert data["history_start"] == "2021-01-01"
        assert data["history_end"] == "2025-12-31"


def test_forecast_endpoint_returns_aligned_series(mart_forecast_built):
    with TestClient(eatp016_app_main.app) as client:
        options = client.get("/api/series-options").json()
        store_key = options["stores"][0]["store_key"]
        category = options["categories"][0]
        r = client.get(f"/api/forecast?store_key={store_key}&category={category}")
        assert r.status_code == 200
        data = r.json()
        assert len(data["categories"]) == len(data["historical"]) == len(data["forecast"])
        assert len(data["categories"]) == len(data["lower"]) == len(data["upper"])
        # 13 weeks of forecast should be present and non-null.
        forecast_values = [v for v in data["forecast"] if v is not None]
        assert len(forecast_values) >= 13


def test_forecast_endpoint_weeks_are_spaced_exactly_7_days_apart(mart_forecast_built):
    """Regression test: week_start_date must come from dim_date's own ISO
    week spine, not MIN(calendar_date) over only the days with a sale --
    the latter misreports a week's start whenever nothing sold on its
    Monday, breaking the 7-day spacing every chart on this page assumes.
    """
    with TestClient(eatp016_app_main.app) as client:
        options = client.get("/api/series-options").json()
        store_key = options["stores"][0]["store_key"]
        category = options["categories"][0]
        r = client.get(f"/api/forecast?store_key={store_key}&category={category}")
        dates = [date.fromisoformat(c) for c in r.json()["categories"]]
        gaps = {(b - a).days for a, b in pairwise(dates)}
        assert gaps == {7}


def test_accuracy_endpoint_reports_baseline_and_candidates(warehouse_built):
    with TestClient(eatp016_app_main.app) as client:
        r = client.get("/api/accuracy")
        assert r.status_code == 200
        data = r.json()
        if not data["available"]:
            return
        models = {row["model"] for row in data["overall"]}
        assert "seasonal_naive" in models
