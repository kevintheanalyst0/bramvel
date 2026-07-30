"""Acceptance criterion: "Gross Margin % computed at line, store, country and
total level is correct at each — not an average of averages." Each grain is
checked against hand-written SQL computed independently in this test, not
against the engine's own intermediate values.

Comparisons use pytest.approx: DuckDB's parallel aggregation can sum ~4.8M
floats in a different order between the engine's query and the hand-written
one, producing a difference at the 1e-9 relative scale — floating-point
noise, not a correctness gap.
"""

import pytest

from bramvel_platform.semantic.engine.builder import QueryRequest
from bramvel_platform.semantic.engine.resolver import resolve


def test_total_grain(con, registry):
    engine_value = resolve(con, QueryRequest(metric="gross_margin_pct"), registry)[0][
        "gross_margin_pct"
    ]
    hand_value = con.execute(
        "SELECT (SUM(net_sales_amount_eur) - SUM(cost_amount_eur)) / NULLIF(SUM(net_sales_amount_eur), 0) "
        "FROM core.fact_sales_line"
    ).fetchone()[0]
    assert engine_value == pytest.approx(hand_value, rel=1e-9)


def test_line_grain_matches_hand_sql_per_product_category(con, registry):
    engine_rows = resolve(
        con, QueryRequest(metric="gross_margin_pct", dimensions=["product.category"]), registry
    )
    engine_by_key = {row["product_category"]: row["gross_margin_pct"] for row in engine_rows}

    hand = con.execute(
        """
        SELECT p.category,
            (SUM(f.net_sales_amount_eur) - SUM(f.cost_amount_eur)) / NULLIF(SUM(f.net_sales_amount_eur), 0)
        FROM core.fact_sales_line f JOIN core.dim_product p ON f.product_key = p.product_key
        GROUP BY p.category
        """
    ).fetchall()

    assert len(hand) > 0
    for category, expected in hand:
        assert engine_by_key[category] == pytest.approx(expected, rel=1e-9)


def test_store_grain_matches_hand_sql_for_every_store(con, registry):
    engine_rows = resolve(
        con, QueryRequest(metric="gross_margin_pct", dimensions=["store.store_id"]), registry
    )
    engine_by_store = {row["store_store_id"]: row["gross_margin_pct"] for row in engine_rows}

    hand = con.execute(
        """
        SELECT s.store_id,
            (SUM(f.net_sales_amount_eur) - SUM(f.cost_amount_eur)) / NULLIF(SUM(f.net_sales_amount_eur), 0)
        FROM core.fact_sales_line f JOIN core.dim_store s ON f.store_key = s.store_key
        GROUP BY s.store_id
        """
    ).fetchall()

    assert len(hand) > 400  # sanity: every store in the dev warehouse is present
    for store_id, expected in hand:
        assert engine_by_store[store_id] == pytest.approx(expected, rel=1e-9)


def test_country_grain_matches_hand_sql(con, registry):
    engine_rows = resolve(
        con,
        QueryRequest(metric="gross_margin_pct", dimensions=["geography.country_code"]),
        registry,
    )
    engine_by_country = {
        row["geography_country_code"]: row["gross_margin_pct"] for row in engine_rows
    }

    hand = con.execute(
        """
        SELECT g.country_code,
            (SUM(f.net_sales_amount_eur) - SUM(f.cost_amount_eur)) / NULLIF(SUM(f.net_sales_amount_eur), 0)
        FROM core.fact_sales_line f JOIN core.dim_geography g ON f.geography_key = g.geography_key
        GROUP BY g.country_code
        """
    ).fetchall()

    assert len(hand) > 0
    for country_code, expected in hand:
        assert engine_by_country[country_code] == pytest.approx(expected, rel=1e-9)


def test_total_is_not_an_average_of_store_margins(con, registry):
    """The trap this criterion guards against: averaging pre-computed
    per-store ratios gives a different (wrong) number than recomputing the
    ratio from re-aggregated totals. Confirm the engine's total does NOT
    match the naive (and wrong) average of the per-store margins.
    """
    total = resolve(con, QueryRequest(metric="gross_margin_pct"), registry)[0]["gross_margin_pct"]
    per_store = resolve(
        con, QueryRequest(metric="gross_margin_pct", dimensions=["store.store_id"]), registry
    )
    naive_average_of_ratios = sum(r["gross_margin_pct"] for r in per_store) / len(per_store)

    assert total != pytest.approx(naive_average_of_ratios, rel=1e-6)
