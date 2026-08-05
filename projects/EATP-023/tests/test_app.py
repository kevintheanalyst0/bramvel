"""Smoke tests for the app's API endpoints -- same TestClient-with-lifespan
pattern as EATP-008..024's own tests/test_app.py.
"""

from __future__ import annotations

import eatp023_app_main
import pytest
from fastapi.testclient import TestClient


def test_meta_reports_mode_and_five_roles():
    with TestClient(eatp023_app_main.app) as client:
        r = client.get("/api/meta")
        assert r.status_code == 200
        data = r.json()
        assert data["mode"] in ("demo", "live")
        assert {role["code"] for role in data["roles"]} == {"ceo", "cfo", "cco", "coo", "csco"}


def test_scenarios_endpoint_returns_ten_pre_authored_entries():
    with TestClient(eatp023_app_main.app) as client:
        r = client.get("/api/scenarios")
        assert r.status_code == 200
        data = r.json()
        assert len(data) == 10
        assert all("scenario_label" in s for s in data)


def test_scenario_detail_returns_a_full_briefing():
    with TestClient(eatp023_app_main.app) as client:
        r = client.get("/api/scenario/ceo/0")
        assert r.status_code == 200
        data = r.json()
        assert data["role_code"] == "CEO"
        assert data["from_scenario_library"] is True
        assert len(data["headline"]) == 5


def test_scenario_detail_out_of_range_is_404():
    with TestClient(eatp023_app_main.app) as client:
        r = client.get("/api/scenario/ceo/999")
        assert r.status_code == 404


def test_unknown_role_is_404():
    with TestClient(eatp023_app_main.app) as client:
        r = client.get("/api/briefing/cxo")
        assert r.status_code == 404


def test_briefing_endpoint_computes_live_when_warehouse_is_available(warehouse_built):
    with TestClient(eatp023_app_main.app) as client:
        r = client.get("/api/briefing/ceo")
        assert r.status_code == 200
        data = r.json()
        assert data["from_scenario_library"] is False
        assert data["role_code"] == "CEO"
        assert len(data["headline"]) == 5
        assert data["decomposition"] is not None


def test_briefing_endpoint_headline_values_are_only_from_the_semantic_layer(warehouse_built):
    """Every headline value returned by the API must equal a direct
    resolve() call for the same metric/period -- guards against the
    narrative ever substituting a model-generated number for a real one.
    """
    from bramvel_platform.lib.db import get_duckdb_connection
    from bramvel_platform.semantic.engine.builder import QueryRequest
    from bramvel_platform.semantic.engine.registry import load_registry
    from bramvel_platform.semantic.engine.resolver import resolve

    con = get_duckdb_connection(read_only=True)
    registry = load_registry()

    with TestClient(eatp023_app_main.app) as client:
        data = client.get("/api/briefing/ceo").json()

    for h in data["headline"]:
        expected = resolve(
            con,
            QueryRequest(
                metric=h["metric"], period_start=h["period_start"], period_end=h["period_end"]
            ),
            registry,
        )[0][h["metric"]]
        # DuckDB's parallel floating-point summation is not bit-for-bit
        # order-stable across separate query executions -- rel=1e-9 absorbs
        # that noise while still catching a real discrepancy.
        assert h["current_value"] == pytest.approx(expected, rel=1e-9)
    con.close()
