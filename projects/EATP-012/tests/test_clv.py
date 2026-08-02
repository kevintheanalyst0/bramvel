"""Unit tests for src/clv/model.py against the built dev warehouse.
Asserts the model's own arithmetic and documented clamps/fallbacks -- not
the underlying churn_rate_pct/gross-margin figures, which are
bramvel_platform.semantic's job (bramvel_platform/semantic/tests) and the
dbt schema tests on mart_customer.customer_rfm.
"""

from __future__ import annotations

import pytest
from eatp012_clv import model as clv_model

from bramvel_platform.lib.db import get_duckdb_connection
from bramvel_platform.lib.parameters import GROSS_MARGIN


@pytest.fixture(scope="module")
def con(warehouse_built):
    connection = get_duckdb_connection(read_only=True)
    yield connection
    connection.close()


def test_expected_lifespan_is_one_over_churn():
    lifespan, clamped = clv_model._expected_lifespan_years(0.25)
    assert lifespan == pytest.approx(4.0)
    assert not clamped


def test_expected_lifespan_clamps_at_bounds():
    high_churn_lifespan, _high_clamped = clv_model._expected_lifespan_years(0.99)
    assert high_churn_lifespan >= clv_model.MIN_LIFESPAN_YEARS
    low_churn_lifespan, low_clamped = clv_model._expected_lifespan_years(0.01)
    assert low_churn_lifespan == clv_model.MAX_LIFESPAN_YEARS
    assert low_clamped
    zero_lifespan, zero_clamped = clv_model._expected_lifespan_years(0)
    assert zero_lifespan == clv_model.MAX_LIFESPAN_YEARS
    assert zero_clamped


def test_compute_customer_clv_formula(con):
    rows, assumptions = clv_model.compute_customer_clv(con.cursor())
    assert len(rows) == 15_000
    for row in rows:
        expected = (
            row["net_sales_12mo_eur"]
            * assumptions.expected_lifespan_years
            * row["gross_margin_pct_used"]
        )
        assert row["clv_eur"] == pytest.approx(expected)
        # A customer with no trailing-12-month activity scores CLV = 0
        # (this model's stated forward-looking limitation).
        if row["net_sales_12mo_eur"] == 0:
            assert row["clv_eur"] == 0


def test_margin_fallback_used_only_without_trailing_activity(con):
    rows, _ = clv_model.compute_customer_clv(con.cursor())
    for row in rows:
        if row["gross_margin_pct_12mo"] is None:
            assert row["margin_source"] == "company_average"
            assert row["gross_margin_pct_used"] == GROSS_MARGIN
        else:
            assert row["margin_source"] == "customer"
            assert row["gross_margin_pct_used"] == row["gross_margin_pct_12mo"]


def test_clv_tiers_cover_every_customer(con):
    rows, _ = clv_model.compute_customer_clv(con.cursor())
    tiers = clv_model.clv_tiers(rows)
    assert {t["tier"] for t in tiers} == {"Inactive", "Bronze", "Silver", "Gold", "Platinum"}
    assert sum(t["customer_count"] for t in tiers) == len(rows)
