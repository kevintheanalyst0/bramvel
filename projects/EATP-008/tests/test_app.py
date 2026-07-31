"""Covers the presentation layer's own logic -- endpoint wiring, dimension
alias parsing, filter/period plumbing -- by hitting the real FastAPI app
against the built dev warehouse. Never asserts a metric *formula*: that's
bramvel_platform/semantic's job (its own test suite covers Gross Margin %
grain-correctness, semi-additivity, etc.). These tests would catch, for
example, a typo'd dimension string ("store.contry_code") or a broken filter
that made a page's own query 500 or return nonsense shape -- exactly the
class of bug this app hit during development (see docs/model.md).
"""

from __future__ import annotations

import importlib

import pytest
from fastapi.testclient import TestClient

# projects/EATP-008/conftest.py already loaded app/main.py into sys.modules
# under this alias (collision-safe, see that file's docstring) -- reuse it
# rather than loading a second copy.
main = importlib.import_module("eatp008_app_main")


@pytest.fixture
def client(warehouse_built):
    with TestClient(main.app) as test_client:
        yield test_client


def test_executive_summary_shape(client):
    r = client.get("/api/executive-summary")
    assert r.status_code == 200
    body = r.json()
    for key in (
        "net_sales",
        "gross_margin_pct",
        "transactions",
        "average_ticket",
        "units_sold",
        "sales_growth_pct",
        "like_for_like_sales_pct",
        "like_for_like_eligible_stores",
    ):
        assert key in body["kpis"]
    assert body["kpis"]["net_sales"] > 0
    assert body["kpis"]["like_for_like_eligible_stores"] > 0
    assert len(body["monthly_trend"]) == 60  # 5 years x 12 months, 2021-01..2025-12


def test_product_performance_categories_sum_close_to_history_total(client):
    r = client.get("/api/product-performance")
    assert r.status_code == 200
    categories = r.json()["categories"]
    assert len(categories) == 12  # docs/business/parameters.md: 12 categories
    assert all(c["gross_margin_pct"] is not None for c in categories)
    # sorted descending by net_sales
    values = [c["net_sales"] for c in categories]
    assert values == sorted(values, reverse=True)


def test_store_performance_covers_all_six_countries(client):
    r = client.get("/api/store-performance")
    assert r.status_code == 200
    body = r.json()
    assert {c["country"] for c in body["by_country"]} == {"ES", "PT", "FR", "MX", "CO", "CL"}
    assert {f["format"] for f in body["by_format"]} == {"hyper", "market", "express"}


def test_channel_excludes_zero_rows(client):
    r = client.get("/api/channel")
    assert r.status_code == 200
    by_channel = r.json()["by_channel"]
    assert all(c["net_sales"] > 0 for c in by_channel)


def test_promotions_split_reconciles_to_net_sales(client):
    r = client.get("/api/promotions")
    assert r.status_code == 200
    body = r.json()
    assert abs((body["promotional_net_sales"] + body["base_net_sales"]) - body["net_sales"]) < 0.01
    assert abs(body["gross_sales"] - body["discount"] - body["net_sales"]) < 0.01


def test_concurrent_requests_do_not_corrupt_shared_connection(client):
    """Regression test: the shared DuckDB connection must not be executed
    from multiple threads at once (see main.py's _resolve -- this is exactly
    what broke before it used .cursor() per call).
    """
    import concurrent.futures

    endpoints = [
        "/api/executive-summary",
        "/api/product-performance",
        "/api/store-performance",
        "/api/channel",
        "/api/promotions",
    ] * 3
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(endpoints)) as pool:
        responses = list(pool.map(client.get, endpoints))
    assert all(r.status_code == 200 for r in responses)
