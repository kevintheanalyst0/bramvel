"""Smoke tests for the app's API endpoints -- same TestClient-with-lifespan
pattern as EATP-008..024's own tests/test_app.py.
"""

from __future__ import annotations

import eatp025_app_main
from fastapi.testclient import TestClient


def test_meta_reports_mode_and_scenario_count():
    with TestClient(eatp025_app_main.app) as client:
        r = client.get("/api/meta")
        assert r.status_code == 200
        data = r.json()
        assert data["mode"] in ("demo", "live")
        assert data["n_scenarios"] > 0


def test_cards_returns_the_scenario_library():
    with TestClient(eatp025_app_main.app) as client:
        r = client.get("/api/cards")
        assert r.status_code == 200
        data = r.json()
        assert len(data) > 0
        required_fields = {
            "method",
            "customer_display",
            "product_display",
            "confidence_pct",
            "confidence_level",
            "expected_impact_eur",
            "recommended_action",
            "priority",
            "basis",
        }
        assert required_fields <= set(data[0])


def test_narrate_falls_back_to_deterministic_text_without_api_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with TestClient(eatp025_app_main.app) as client:
        cards = client.get("/api/cards").json()
        card_id = cards[0]["id"]
        r = client.post("/api/narrate", json={"card_id": card_id})
        assert r.status_code == 200
        data = r.json()
        assert data["mode"] == "demo"
        assert data["text"] == cards[0]["recommended_action"]


def test_narrate_unknown_card_id_is_404():
    with TestClient(eatp025_app_main.app) as client:
        r = client.post("/api/narrate", json={"card_id": "does-not-exist"})
        assert r.status_code == 404
