"""app/main.py's own package is named plain `app` — deliberately not added
to sys.path anywhere (see conftest.py's docstring) so it can't collide with
another EATP project's own `app/` package in the same pytest session. Loaded
here by file path instead, under a name unique to this project.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_MAIN_PATH = Path(__file__).resolve().parents[1] / "app" / "main.py"
_spec = importlib.util.spec_from_file_location("eatp003_app_main", _MAIN_PATH)
_module = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = _module  # pydantic resolves forward refs via sys.modules
_spec.loader.exec_module(_module)
app = _module.app


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


def test_facets(client):
    r = client.get("/api/facets")
    assert r.status_code == 200
    body = r.json()
    assert set(body["domains"]) == {
        "sales",
        "inventory",
        "procurement",
        "finance",
        "customer",
        "hr",
        "logistics",
        "customer_service",
    }
    assert set(body["certification_statuses"]) == {"certified", "blocked"}


def test_list_metrics_unfiltered(client):
    r = client.get("/api/metrics")
    assert r.status_code == 200
    assert len(r.json()) == 70


def test_list_metrics_filtered_by_domain(client):
    r = client.get("/api/metrics", params={"domain": "hr"})
    assert r.status_code == 200
    body = r.json()
    assert len(body) == 8
    assert all(m["domain"] == "hr" for m in body)


def test_list_metrics_search(client):
    r = client.get("/api/metrics", params={"q": "margin"})
    assert r.status_code == 200
    assert len(r.json()) >= 1


def test_get_metric_detail(client):
    r = client.get("/api/metrics/gross_margin_pct")
    assert r.status_code == 200
    body = r.json()
    assert body["display_name"] == "Gross Margin %"
    assert body["lineage"]["kind"] == "sql"
    assert body["change_history"]


def test_get_blocked_metric_detail(client):
    r = client.get("/api/metrics/sales_per_sqm")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "blocked"
    assert body["lineage"]["kind"] == "blocked"
    assert body["lineage"]["columns"] == []


def test_unknown_metric_is_404(client):
    r = client.get("/api/metrics/does_not_exist")
    assert r.status_code == 404


def test_index_html_is_served(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert "Enterprise KPI Catalog" in r.text


def test_design_tokens_are_served(client):
    r = client.get("/design/tokens.css")
    assert r.status_code == 200
    assert "--hue-amber" in r.text
