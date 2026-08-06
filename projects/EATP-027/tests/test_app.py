"""Smoke tests for the portal's FastAPI app -- same TestClient pattern as
every other EATP project's own tests/test_app.py."""

from __future__ import annotations

import eatp027_app_main
from fastapi.testclient import TestClient


def test_index_page_is_served():
    with TestClient(eatp027_app_main.app) as client:
        r = client.get("/")
        assert r.status_code == 200
        assert "Platform Portal" in r.text or "Bramvel" in r.text


def test_portfolio_json_is_served_and_shaped_correctly():
    with TestClient(eatp027_app_main.app) as client:
        r = client.get("/data/portfolio.json")
        assert r.status_code == 200
        data = r.json()
        assert len(data["projects"]) == 27
        assert len(data["groups"]) == 4


def test_design_assets_are_served():
    with TestClient(eatp027_app_main.app) as client:
        r = client.get("/design/tokens.css")
        assert r.status_code == 200
        r = client.get("/design/static/charts.js")
        assert r.status_code == 200
