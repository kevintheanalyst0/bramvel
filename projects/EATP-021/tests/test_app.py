"""Smoke tests for the dashboard's API endpoints against the built `dev`
warehouse -- same TestClient-with-lifespan pattern as EATP-008..020's own
tests/test_app.py.
"""

from __future__ import annotations

from datetime import date
from itertools import pairwise

import eatp021_app_main
import pytest
from fastapi.testclient import TestClient


def test_meta_reports_history_window(warehouse_built):
    with TestClient(eatp021_app_main.app) as client:
        r = client.get("/api/meta")
        assert r.status_code == 200
        data = r.json()
        assert data["history_start"] == "2021-01-01"
        assert data["history_end"] == "2025-12-31"


def test_series_options_has_46_series_across_three_streams(volume_forecast_built):
    with TestClient(eatp021_app_main.app) as client:
        r = client.get("/api/series-options")
        assert r.status_code == 200
        data = r.json()
        assert len(data["store_txn"]) == 18
        assert len(data["warehouse_throughput"]) == 22
        assert len(data["service_case"]) == 6


def test_forecast_endpoint_returns_aligned_series(volume_forecast_built):
    with TestClient(eatp021_app_main.app) as client:
        options = client.get("/api/series-options").json()
        key = options["store_txn"][0]["series_key"]
        r = client.get(f"/api/forecast?series_type=store_txn&series_key={key}")
        assert r.status_code == 200
        data = r.json()
        assert len(data["categories"]) == len(data["historical"]) == len(data["forecast"])
        assert len(data["categories"]) == len(data["lower"]) == len(data["upper"])
        forecast_values = [v for v in data["forecast"] if v is not None]
        assert len(forecast_values) >= 42


def test_forecast_endpoint_days_are_spaced_exactly_1_day_apart(volume_forecast_built):
    with TestClient(eatp021_app_main.app) as client:
        options = client.get("/api/series-options").json()
        key = options["warehouse_throughput"][0]["series_key"]
        r = client.get(f"/api/forecast?series_type=warehouse_throughput&series_key={key}")
        dates = [d for d in r.json()["categories"]]
        parsed = [date.fromisoformat(d) for d in dates]
        gaps = {(b - a).days for a, b in pairwise(parsed)}
        assert gaps == {1}


def test_capacity_endpoint_returns_gantt_shape(volume_forecast_built):
    with TestClient(eatp021_app_main.app) as client:
        r = client.get("/api/capacity?series_type=service_case")
        assert r.status_code == 200
        data = r.json()
        assert len(data["rows"]) == 6
        assert all("start" in t and "end" in t and "color" in t for t in data["tasks"])


def test_seasonality_endpoint_returns_7_dow_and_up_to_12_months(volume_forecast_built):
    with TestClient(eatp021_app_main.app) as client:
        options = client.get("/api/series-options").json()
        key = options["service_case"][0]["series_key"]
        r = client.get(f"/api/seasonality?series_type=service_case&series_key={key}")
        assert r.status_code == 200
        data = r.json()
        assert len(data["dow_index"]) == 7
        assert 1 <= len(data["month_index"]) <= 12


def test_intraday_endpoint_shares_sum_to_one(warehouse_built):
    with TestClient(eatp021_app_main.app) as client:
        r = client.get("/api/intraday?store_format=hyper")
        assert r.status_code == 200
        data = r.json()
        assert sum(data["share"]) == pytest.approx(1.0)


def test_accuracy_endpoint_reports_baseline_and_candidate(warehouse_built):
    with TestClient(eatp021_app_main.app) as client:
        r = client.get("/api/accuracy")
        assert r.status_code == 200
        data = r.json()
        if not data["available"]:
            return
        models = {row["model"] for row in data["overall"]}
        assert "seasonal_naive" in models
        assert "lightgbm" in models
