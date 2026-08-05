"""Smoke tests for the app's API endpoints -- same TestClient-with-lifespan
pattern as EATP-008..024's own tests/test_app.py.
"""

from __future__ import annotations

import eatp022_app_main
from fastapi.testclient import TestClient


def test_meta_reports_mode_and_metric_count():
    with TestClient(eatp022_app_main.app) as client:
        r = client.get("/api/meta")
        assert r.status_code == 200
        data = r.json()
        assert data["mode"] in ("demo", "live")
        assert data["metric_count"] == 70


def test_examples_returns_one_per_conversation():
    with TestClient(eatp022_app_main.app) as client:
        r = client.get("/api/examples")
        assert r.status_code == 200
        data = r.json()
        assert len(data) > 0
        assert all("question" in e and "language" in e for e in data)


def test_session_then_chat_scenario_hit():
    with TestClient(eatp022_app_main.app) as client:
        session_id = client.post("/api/session").json()["session_id"]
        r = client.post(
            "/api/chat", json={"session_id": session_id, "question": "What is our gross margin?"}
        )
        assert r.status_code == 200
        data = r.json()
        assert data["status"] == "resolved"
        assert data["metric"] == "gross_margin_pct"
        assert data["from_scenario_library"] is True


def test_chat_without_session_is_rejected():
    with TestClient(eatp022_app_main.app) as client:
        r = client.post("/api/chat", json={"session_id": "not-a-real-session", "question": "hi"})
        assert r.status_code == 404


def test_multi_turn_followup_via_api(warehouse_built):
    with TestClient(eatp022_app_main.app) as client:
        session_id = client.post("/api/session").json()["session_id"]
        first = client.post(
            "/api/chat",
            json={"session_id": session_id, "question": "What is our supplier lead time?"},
        ).json()
        assert first["status"] == "resolved"
        assert first["from_scenario_library"] is False

        second = client.post(
            "/api/chat", json={"session_id": session_id, "question": "and last quarter?"}
        ).json()
        assert second["status"] == "resolved"
        assert second["metric"] == "supplier_lead_time"
        assert second["followup"] is True
