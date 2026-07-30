"""Acceptance criterion: "Semi-additive metrics refuse to sum across time and
return an error if attempted."
"""

import pytest

from bramvel_platform.semantic.engine.builder import QueryRequest, SemiAdditiveError
from bramvel_platform.semantic.engine.resolver import resolve

SEMI_ADDITIVE_METRICS = ["on_hand_units", "inventory_value", "headcount"]


@pytest.mark.parametrize("metric_name", SEMI_ADDITIVE_METRICS)
def test_explicit_sum_across_time_is_refused(con, registry, metric_name):
    request = QueryRequest(
        metric=metric_name, period_start="2025-01-01", period_end="2025-12-01", time_semantics="sum"
    )
    with pytest.raises(SemiAdditiveError):
        resolve(con, request, registry)


@pytest.mark.parametrize("metric_name", SEMI_ADDITIVE_METRICS)
def test_default_time_semantics_resolves_to_latest_snapshot_not_a_sum(con, registry, metric_name):
    """Without an explicit override, the engine must never silently sum
    every snapshot in the range — it must narrow to the latest one per group.
    """
    metric = registry[metric_name]
    fact = metric.terms[0].fact if metric.type == "base" else metric.numerator[0].fact
    date_col = metric.snapshot_key or "date_key"

    request = QueryRequest(metric=metric_name, period_start="2025-01-01", period_end="2025-12-01")
    resolved_value = resolve(con, request, registry)[0][metric_name]

    naive_sum_across_every_snapshot = con.execute(
        f"SELECT SUM(on_hand_quantity) FROM core.{fact} WHERE {date_col} BETWEEN 20250101 AND 20251201"
        if fact == "fact_inventory_snapshot" and metric_name == "on_hand_units"
        else f"SELECT COUNT(DISTINCT employee_key) FROM core.{fact} WHERE {date_col} BETWEEN 20250101 AND 20251201"
        if fact == "fact_employee_snapshot"
        else f"SELECT SUM(on_hand_value_eur) FROM core.{fact} WHERE {date_col} BETWEEN 20250101 AND 20251201"
    ).fetchone()[0]

    assert resolved_value != naive_sum_across_every_snapshot


def test_latest_matches_hand_written_global_latest_snapshot(con, registry):
    request = QueryRequest(
        metric="on_hand_units", period_start="2025-01-01", period_end="2025-03-31"
    )
    resolved_value = resolve(con, request, registry)[0]["on_hand_units"]

    hand_value = con.execute(
        """
        SELECT SUM(on_hand_quantity) FROM core.fact_inventory_snapshot
        WHERE date_key = (SELECT MAX(date_key) FROM core.fact_inventory_snapshot WHERE date_key BETWEEN 20250101 AND 20250331)
        """
    ).fetchone()[0]

    assert resolved_value == pytest.approx(hand_value, rel=1e-9)
