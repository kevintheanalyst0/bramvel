"""app/main.py's own package is named plain `app` -- deliberately not put on
sys.path (see conftest.py's docstring). Loaded here by file path instead,
under a name unique to this project, mirroring EATP-004/006's test_app.py.

Runs entirely against the committed outputs/lineage_graph.json snapshot --
no dbt manifest or live DuckDB connection touched, so this test needs no
live warehouse.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_MAIN_PATH = Path(__file__).resolve().parents[1] / "app" / "main.py"
_spec = importlib.util.spec_from_file_location("eatp007_app_main", _MAIN_PATH)
_module = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = _module
_spec.loader.exec_module(_module)
app = _module.app


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


def test_stats(client):
    r = client.get("/api/stats")
    assert r.status_code == 200
    body = r.json()
    assert body["node_count"] > 0
    assert body["edge_count"] > 0
    assert set(body["by_layer"]) >= {"raw", "stg", "core", "semantic", "powerbi"}


def test_relations_lists_known_facts_and_dimensions(client):
    r = client.get("/api/relations")
    assert r.status_code == 200
    names = {rel["name"] for rel in r.json()}
    assert "fact_sales_line" in names
    assert "dim_product" in names


def test_search_finds_a_known_column(client):
    r = client.get("/api/search", params={"q": "net_sales_amount_eur"})
    assert r.status_code == 200
    results = r.json()
    assert any(res["column"] == "net_sales_amount_eur" for res in results)


def test_search_with_empty_query_returns_nothing(client):
    r = client.get("/api/search", params={"q": ""})
    assert r.status_code == 200
    assert r.json() == []


def test_relation_lineage_upstream_reaches_raw(client):
    r = client.get("/api/relations/fact_sales_line/lineage", params={"direction": "upstream"})
    assert r.status_code == 200
    body = r.json()
    layers = {n["layer"] for n in body["nodes"]}
    assert "raw" in layers
    assert "core" in layers


def test_relation_lineage_unknown_relation_404s(client):
    r = client.get("/api/relations/does_not_exist/lineage")
    assert r.status_code == 404


def test_node_lineage_backward_from_a_core_column(client):
    node_id = "core:fact_sales_line.net_sales_amount_eur"
    r = client.get(f"/api/nodes/{node_id}/lineage", params={"direction": "upstream"})
    assert r.status_code == 200
    body = r.json()
    assert any(n["layer"] == "raw" for n in body["nodes"])


def test_node_lineage_unknown_node_404s(client):
    r = client.get("/api/nodes/core:does_not_exist.col/lineage")
    assert r.status_code == 404


def test_impact_from_a_raw_column_reaches_metrics_and_measures(client):
    r = client.get("/api/nodes/raw:sales_line.gross_amount/impact")
    assert r.status_code == 200
    body = r.json()
    assert body["total_affected"] > 0
    assert body["by_layer"].get("semantic")
    assert body["by_layer"].get("powerbi")


def test_static_ui_is_served(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "Enterprise Data Lineage Framework" in r.text
