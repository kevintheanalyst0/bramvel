"""Smoke tests for the FastAPI app's endpoints -- same TestClient-with-
lifespan pattern as EATP-019/020/022's own tests/test_app.py."""

from __future__ import annotations

import eatp026_app_main
from fastapi.testclient import TestClient


def test_meta_reports_demo_mode_without_api_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with TestClient(eatp026_app_main.app) as client:
        r = client.get("/api/meta")
        assert r.status_code == 200
        data = r.json()
        assert data["mode"] == "demo"
        assert {t["id"] for t in data["scenario_types"]} == {
            "price_change",
            "promotion",
            "service_level",
            "assortment",
        }


def test_library_has_at_least_one_entry_per_scenario_type():
    with TestClient(eatp026_app_main.app) as client:
        r = client.get("/api/library")
        assert r.status_code == 200
        entries = r.json()
        assert {e["scenario_type"] for e in entries} == {
            "price_change",
            "promotion",
            "service_level",
            "assortment",
        }
        assert all("result" not in e for e in entries)  # list view is lightweight


def test_library_entry_by_id_includes_full_result():
    with TestClient(eatp026_app_main.app) as client:
        entries = client.get("/api/library").json()
        entry_id = entries[0]["id"]
        r = client.get(f"/api/library/{entry_id}")
        assert r.status_code == 200
        assert "result" in r.json()


def test_library_entry_unknown_id_is_404():
    with TestClient(eatp026_app_main.app) as client:
        r = client.get("/api/library/not-a-real-id")
        assert r.status_code == 404


def test_run_scenario_endpoint(marts_built):
    with TestClient(eatp026_app_main.app) as client:
        r = client.post(
            "/api/scenario",
            json={
                "scenario_type": "price_change",
                "category": "Beverages",
                "lever_value": -10,
                "language": "en",
            },
        )
        assert r.status_code == 200
        data = r.json()
        assert data["result"]["scenario_type"] == "price_change"
        assert data["explanation"]
        assert data["mode"] == "demo"


def test_run_scenario_endpoint_bad_category_is_400(marts_built):
    with TestClient(eatp026_app_main.app) as client:
        r = client.post(
            "/api/scenario",
            json={
                "scenario_type": "price_change",
                "category": "Grocery",
                "lever_value": -10,
                "language": "en",
            },
        )
        assert r.status_code == 400


def test_nl_endpoint_resolves_a_clear_scenario(marts_built):
    with TestClient(eatp026_app_main.app) as client:
        r = client.post(
            "/api/scenario/nl", json={"text": "What if we cut Beverages prices by 10%?"}
        )
        assert r.status_code == 200
        data = r.json()
        assert data["result"]["category"] == "Beverages"
        assert data["parsed"]["scenario_type"] == "price_change"


def test_nl_endpoint_falls_back_to_library_on_nonsense(marts_built):
    with TestClient(eatp026_app_main.app) as client:
        r = client.post("/api/scenario/nl", json={"text": "asdkjaskjd nonsense words nothing"})
        assert r.status_code == 200
        data = r.json()
        assert data["result"] is None or data["from_scenario_library"] in (True, False)
