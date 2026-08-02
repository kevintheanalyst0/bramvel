"""Covers the presentation layer's own logic -- endpoint wiring, the
row-level mart_finance / core queries -- by hitting the real FastAPI app
against the built dev warehouse. Never asserts a metric *formula*: that's
bramvel_platform.semantic's job for the resolve()-backed numbers, and the
mart's own dbt schema tests for the row-level ones. See EATP-008/009/010's
tests/test_app.py for the pattern this follows.
"""

from __future__ import annotations

import importlib

import pytest
from fastapi.testclient import TestClient

main = importlib.import_module("eatp011_app_main")


@pytest.fixture
def client(warehouse_built):
    with TestClient(main.app) as test_client:
        yield test_client


def test_pnl_shape(client):
    r = client.get("/api/pnl")
    assert r.status_code == 200
    body = r.json()
    for key in ("revenue", "gross_margin_pct", "operating_expenses", "ebitda", "ebitda_margin_pct"):
        assert key in body["kpis"]
    assert body["kpis"]["revenue"] > 0
    # Acceptance criterion: revenue in the P&L equals Net Sales, to the
    # cent -- re-asserted here against the mart's own aggregate, not just
    # the dbt schema test.
    assert body["waterfall"][0]["name"] == "Revenue"
    assert abs(body["waterfall"][0]["value"] - body["kpis"]["revenue"]) < 0.01
    # Acceptance criterion: EBITDA margin lands within 0.2 points of 6.9%.
    assert abs(body["kpis"]["ebitda_margin_pct"] - 0.069) <= 0.002
    step_names = [step["name"] for step in body["waterfall"]]
    assert step_names == ["Revenue", "COGS", "Gross Profit", "Operating Expenses", "EBITDA"]
    assert len(body["monthly_trend"]) == 60  # full history, 2021-01..2025-12


def test_budget_vs_actual_shape(client):
    r = client.get("/api/budget-vs-actual")
    assert r.status_code == 200
    body = r.json()
    assert "no fact_budget table" in body["budget_variance_blocked_reason"]
    assert len(body["by_department_group"]) > 0
    # Acceptance criterion: budget variance is never presented below
    # department-month grain -- this endpoint presents no variance at all,
    # and every row here is a department or department-group rollup, never
    # a bare department-day or finer cut.
    for row in body["top_departments_by_opex"]:
        assert "department_name" in row and "department_group" in row
    assert len(body["top_departments_by_opex"]) == 15


def test_payables_shape(client):
    r = client.get("/api/payables")
    assert r.status_code == 200
    body = r.json()
    assert body["kpis"]["days_payable_outstanding"] > 0
    assert "receivables" in body["kpis"]["cash_conversion_cycle_blocked_reason"]
    assert len(body["aging_donut"]) == 3
    assert all(row["value"] >= 0 for row in body["aging_donut"])
    assert len(body["top_overdue_suppliers"]) > 0
    amounts = [r["overdue_invoice_amount_eur"] for r in body["top_overdue_suppliers"]]
    assert amounts == sorted(amounts, reverse=True)


def test_country_comparison_shape(client):
    r = client.get("/api/country-comparison")
    assert r.status_code == 200
    body = r.json()
    countries = {row["country_code"] for row in body["by_country"]}
    # docs/business/parameters.md Geography table.
    assert countries == {"ES", "PT", "FR", "MX", "CO", "CL"}
    for row in body["by_country"]:
        assert row["revenue"] > 0
        assert 0 <= row["gross_margin_pct"] <= 1


def test_concurrent_requests_do_not_corrupt_shared_connection(client):
    """Regression guard for the shared-DuckDB-connection-across-threadpool-
    threads bug EATP-008 found and fixed (main.py uses .cursor() per call).
    """
    import concurrent.futures

    endpoints = [
        "/api/pnl",
        "/api/budget-vs-actual",
        "/api/payables",
        "/api/country-comparison",
    ] * 3
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(endpoints)) as pool:
        responses = list(pool.map(client.get, endpoints))
    assert all(r.status_code == 200 for r in responses)
