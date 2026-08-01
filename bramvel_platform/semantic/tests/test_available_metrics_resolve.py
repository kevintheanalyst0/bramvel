"""Acceptance criterion: "Each metric returns a value identical to
hand-written SQL, verified by test." Cross-fact and computed metrics get a
dedicated hand-SQL comparison here; the generic base/ratio path is already
exhaustively verified at every grain in test_gross_margin_grain.py, so this
file focuses on the metrics that path doesn't cover.
"""

import pytest

from bramvel_platform.semantic.engine.builder import QueryRequest
from bramvel_platform.semantic.engine.resolver import resolve

PERIOD = {"period_start": "2025-01-01", "period_end": "2025-03-31"}


def test_every_available_metric_resolves_without_error(con, registry):
    failures = []
    for name, metric in registry.items():
        if not metric.is_available:
            continue
        request = QueryRequest(metric=name, **PERIOD)
        try:
            rows = resolve(con, request, registry)
        except Exception as e:  # collecting every failure for one clear assertion
            failures.append(f"{name}: {type(e).__name__}: {e}")
            continue
        assert isinstance(rows, list)
        assert len(rows) >= 1
    assert not failures, "\n".join(failures)


def test_return_rate_matches_hand_sql_cross_fact_join(con, registry):
    engine_value = resolve(con, QueryRequest(metric="return_rate_pct"), registry)[0][
        "return_rate_pct"
    ]
    hand_value = con.execute(
        """
        SELECT (SELECT SUM(quantity_returned) FROM core.fact_return_line)
             / NULLIF((SELECT SUM(sold_quantity) FROM core.fact_sales_line), 0)
        """
    ).fetchone()[0]
    assert engine_value == pytest.approx(hand_value, rel=1e-9)


def test_operating_expenses_matches_hand_sql_net_of_debit_credit(con, registry):
    engine_value = resolve(con, QueryRequest(metric="operating_expenses", **PERIOD), registry)[0][
        "operating_expenses"
    ]
    hand_value = con.execute(
        """
        SELECT SUM(debit_amount_eur) - SUM(credit_amount_eur)
        FROM core.fact_gl_entry
        WHERE account_type = 'OPEX' AND date_key BETWEEN 20250101 AND 20250331
        """
    ).fetchone()[0]
    assert engine_value == pytest.approx(hand_value)


def test_shrinkage_pct_matches_hand_sql_and_is_positive(con, registry):
    engine_value = resolve(con, QueryRequest(metric="shrinkage_pct"), registry)[0]["shrinkage_pct"]
    hand_value = con.execute(
        """
        SELECT -(SELECT SUM(movement_value_eur) FROM core.fact_inventory_movement WHERE movement_type = 'SHRINK')
              / NULLIF((SELECT SUM(net_sales_amount_eur) FROM core.fact_sales_line), 0)
        """
    ).fetchone()[0]
    assert engine_value == pytest.approx(hand_value, rel=1e-9)
    assert engine_value > 0


def test_otif_pct_matches_hand_sql(con, registry):
    """EATP-010: otif_pct is scoped to status = 'RECEIVED' in both numerator
    and denominator (bramvel_platform/semantic/registry/procurement.yaml) --
    docs/domains/procurement.md excludes CANCELLED lines from every
    performance metric, and a line still OPEN has no delivery outcome yet to
    judge. The hand-SQL here must carry the same scoping, or this test would
    just be re-asserting the pre-fix formula that double-counted those lines
    in the denominator.
    """
    engine_value = resolve(con, QueryRequest(metric="otif_pct", **PERIOD), registry)[0]["otif_pct"]
    hand_value = con.execute(
        """
        SELECT
            COUNT(*) FILTER (
                WHERE status = 'RECEIVED'
                AND receipt_date_key <= promised_date_key
                AND received_quantity >= 0.98 * ordered_quantity
            )
            * 1.0 / COUNT(*) FILTER (WHERE status = 'RECEIVED')
        FROM core.fact_purchase_order_line
        WHERE order_date_key BETWEEN 20250101 AND 20250331
        """
    ).fetchone()[0]
    assert engine_value == pytest.approx(hand_value)


def test_alias_metrics_equal_their_target(con, registry):
    revenue = resolve(con, QueryRequest(metric="revenue", **PERIOD), registry)[0]["revenue"]
    net_sales = resolve(con, QueryRequest(metric="net_sales", **PERIOD), registry)[0]["net_sales"]
    assert revenue == pytest.approx(net_sales, rel=1e-9)

    finance_margin = resolve(con, QueryRequest(metric="gross_margin_pct_finance"), registry)[0][
        "gross_margin_pct_finance"
    ]
    sales_margin = resolve(con, QueryRequest(metric="gross_margin_pct"), registry)[0][
        "gross_margin_pct"
    ]
    assert finance_margin == pytest.approx(sales_margin, rel=1e-9)
