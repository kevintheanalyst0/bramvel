"""Smoke tests for the app's API endpoints -- same TestClient-with-lifespan
pattern as EATP-008..021's own tests/test_app.py.
"""

from __future__ import annotations

import eatp024_app_main
from fastapi.testclient import TestClient


def test_meta_reports_mode_and_metric_count():
    with TestClient(eatp024_app_main.app) as client:
        r = client.get("/api/meta")
        assert r.status_code == 200
        data = r.json()
        assert data["mode"] in ("demo", "live")
        assert data["metric_count"] == 70


def test_examples_returns_resolved_scenarios_only():
    with TestClient(eatp024_app_main.app) as client:
        r = client.get("/api/examples")
        assert r.status_code == 200
        data = r.json()
        assert len(data) > 0
        assert all("question" in e and "language" in e for e in data)


def test_ask_scenario_library_hit_is_instant_and_marked():
    with TestClient(eatp024_app_main.app) as client:
        r = client.post("/api/ask", json={"question": "What were our net sales last quarter?"})
        assert r.status_code == 200
        data = r.json()
        assert data["status"] == "resolved"
        assert data["from_scenario_library"] is True
        assert data["metric"] == "net_sales"


def test_ask_unresolvable_question():
    with TestClient(eatp024_app_main.app) as client:
        r = client.post("/api/ask", json={"question": "What's the weather forecast for tomorrow?"})
        assert r.status_code == 200
        data = r.json()
        assert data["status"] == "unresolvable"


def test_ask_live_question_against_warehouse(warehouse_built):
    # A question not present in data/scenarios.json -- exercises the real
    # parser + engine path, not the scenario-library instant hit.
    with TestClient(eatp024_app_main.app) as client:
        r = client.post("/api/ask", json={"question": "What is the supplier lead time?"})
        assert r.status_code == 200
        data = r.json()
        assert data["status"] == "resolved"
        assert data["from_scenario_library"] is False
        assert data["metric"] == "supplier_lead_time"
