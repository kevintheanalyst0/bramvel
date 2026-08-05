"""Smoke tests for the dashboard's API endpoints against the built `dev`
warehouse and mart_pricing -- same TestClient-with-lifespan pattern as
EATP-016/017/018/019's own tests/test_app.py.
"""

from __future__ import annotations

import eatp020_app_main
from fastapi.testclient import TestClient


def test_meta_reports_history_window(warehouse_built):
    with TestClient(eatp020_app_main.app) as client:
        r = client.get("/api/meta")
        assert r.status_code == 200
        data = r.json()
        assert data["history_start"] == "2021-01-01"
        assert data["history_end"] == "2025-12-31"


def test_meta_reports_all_12_categories(mart_pricing_built):
    with TestClient(eatp020_app_main.app) as client:
        data = client.get("/api/meta").json()
        assert data["available"]
        assert data["summary"]["n_categories"] == 12


def test_elasticity_categories_returns_12_rows(mart_pricing_built):
    with TestClient(eatp020_app_main.app) as client:
        r = client.get("/api/elasticity/categories")
        assert r.status_code == 200
        data = r.json()
        assert len(data["rows"]) == 12
        assert {row["category"] for row in data["rows"]} == {
            "Fresh Food",
            "Grocery",
            "Frozen",
            "Beverages",
            "Dairy",
            "Bakery",
            "Health & Beauty",
            "Household",
            "Baby",
            "Pet",
            "Home & Living",
            "General Merchandise",
        }


def test_margin_curve_only_available_for_negative_beta_categories(mart_pricing_built):
    with TestClient(eatp020_app_main.app) as client:
        categories = client.get("/api/elasticity/categories").json()["rows"]
        negative = next(r for r in categories if r["beta_price"] < 0)
        positive = next(r for r in categories if r["beta_price"] >= 0)

        neg_curve = client.get(f"/api/margin-curve?category={negative['category']}").json()
        assert neg_curve["available"]
        assert any(row["is_optimal"] for row in neg_curve["rows"])

        pos_curve = client.get(f"/api/margin-curve?category={positive['category']}").json()
        assert not pos_curve["available"]


def test_promotion_lift_returns_12_rows_with_documented_reference(mart_pricing_built):
    with TestClient(eatp020_app_main.app) as client:
        r = client.get("/api/promotion/lift")
        assert r.status_code == 200
        data = r.json()
        assert len(data["rows"]) == 12
        for row in data["rows"]:
            assert 1.0 <= row["documented_uplift_ratio"] <= 3.5


def test_cannibalization_returns_at_least_three_pairs(mart_pricing_built):
    with TestClient(eatp020_app_main.app) as client:
        r = client.get("/api/promotion/cannibalization")
        assert r.status_code == 200
        data = r.json()
        assert len(data["rows"]) >= 3


def test_promotion_scoring_flags_are_booleans(mart_pricing_built):
    with TestClient(eatp020_app_main.app) as client:
        r = client.get("/api/promotion/scoring")
        assert r.status_code == 200
        data = r.json()
        assert len(data["rows"]) == 12
        assert all(isinstance(row["is_underperforming"], bool) for row in data["rows"])
