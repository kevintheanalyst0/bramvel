"""app/main.py's own package is named plain `app` -- deliberately not put on
`sys.path` (see conftest.py's docstring). Loaded here by file path instead,
under a name unique to this project, mirroring EATP-003's test_app.py.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_MAIN_PATH = Path(__file__).resolve().parents[1] / "app" / "main.py"
_spec = importlib.util.spec_from_file_location("eatp004_app_main", _MAIN_PATH)
_module = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = _module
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
    assert "core" in body["schemas"]
    assert "EATP-001" in body["owners"]
    assert set(body["kinds"]) >= {"dimension", "fact"}


def test_coverage(client):
    r = client.get("/api/coverage")
    assert r.status_code == 200
    body = r.json()
    assert body["total_tables"] == 25
    assert body["documented_columns"] > 0


def test_list_tables_unfiltered(client):
    r = client.get("/api/tables")
    assert r.status_code == 200
    assert len(r.json()) == 25


def test_list_tables_filtered_by_schema(client):
    r = client.get("/api/tables", params={"schema": "core"})
    assert r.status_code == 200
    assert all(t["schema"] == "core" for t in r.json())


def test_list_tables_filtered_by_kind(client):
    r = client.get("/api/tables", params={"kind": "fact"})
    assert r.status_code == 200
    body = r.json()
    assert len(body) == 13
    assert all(t["kind"] == "fact" for t in body)


def test_search_by_column_name(client):
    r = client.get("/api/tables", params={"q": "brand_name"})
    assert r.status_code == 200
    names = {t["name"] for t in r.json()}
    assert "dim_product" in names


def test_get_table_detail(client):
    r = client.get("/api/tables/core/dim_product")
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "dim_product"
    assert len(body["columns"]) == body["column_count"]
    assert any(c["name"] == "product_key" for c in body["columns"])


def test_unknown_table_is_404(client):
    r = client.get("/api/tables/core/does_not_exist")
    assert r.status_code == 404


def test_index_html_is_served(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert "Enterprise Metadata Catalog" in r.text


def test_design_tokens_are_served(client):
    r = client.get("/design/tokens.css")
    assert r.status_code == 200
    assert "--hue-violet" in r.text
