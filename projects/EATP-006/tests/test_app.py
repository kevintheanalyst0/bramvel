"""app/main.py's own package is named plain `app` -- deliberately not put on
`sys.path` (see conftest.py's docstring). Loaded here by file path instead,
under a name unique to this project, mirroring EATP-004's test_app.py.

Runs entirely against the committed outputs/ snapshot -- no DuckDB
connection or dbt artefacts touched, so this test needs no live warehouse.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_MAIN_PATH = Path(__file__).resolve().parents[1] / "app" / "main.py"
_spec = importlib.util.spec_from_file_location("eatp006_app_main", _MAIN_PATH)
_module = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = _module
_spec.loader.exec_module(_module)
app = _module.app


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


def test_summary(client):
    r = client.get("/api/summary")
    assert r.status_code == 200
    body = r.json()
    assert body["table_count"] > 0
    assert 0.0 <= body["overall_score"] <= 100.0
    assert set(body["dimension_avg"]) == {
        "completeness",
        "uniqueness",
        "validity",
        "referential_integrity",
        "consistency",
        "timeliness",
        "accuracy",
    }
    assert sum(body["status_counts"].values()) == body["table_count"] * 7


def test_tables_lists_every_scored_table(client):
    r = client.get("/api/tables")
    assert r.status_code == 200
    names = {t["name"] for t in r.json()}
    assert "fact_sales_line" in names
    assert "dim_product" in names
    assert "mdm_customer_crosswalk" in names


def test_get_one_table(client):
    r = client.get("/api/tables/fact_sales_line")
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "fact_sales_line"
    assert len(body["trend"]) == 12


def test_get_unknown_table_404s(client):
    r = client.get("/api/tables/does_not_exist")
    assert r.status_code == 404


def test_issues(client):
    r = client.get("/api/issues")
    assert r.status_code == 200
    body = r.json()
    assert "open" in body and "accepted" in body
