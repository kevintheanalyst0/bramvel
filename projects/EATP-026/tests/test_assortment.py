"""Integration tests for src/simulate/assortment.py against the built `dev`
warehouse."""

from __future__ import annotations

from eatp026_src.simulate import assortment, data


def test_revenue_at_risk_bounds_are_zero_and_full_loss(marts_built):
    con = data.get_connection()
    try:
        result = assortment.run(con, "Household", 50)
    finally:
        con.close()
    revenue_kpi = next(k for k in result.kpis if "Revenue" in k.name)
    assert revenue_kpi.value.high == 0.0
    assert revenue_kpi.value.low < 0.0
    assert revenue_kpi.value.expected == revenue_kpi.value.low / 2


def test_lever_value_is_clamped_to_available_sku_count(marts_built):
    con = data.get_connection()
    try:
        result = assortment.run(con, "Household", 10_000_000)
        ranking = data.fetch_sku_revenue_ranking(con, "Household", result.lever["year"])
        assert result.lever["n_skus_removed"] <= ranking.height
    finally:
        con.close()


def test_fresh_food_has_no_freed_inventory_kpi(marts_built):
    con = data.get_connection()
    try:
        result = assortment.run(con, "Fresh Food", 50)
    finally:
        con.close()
    assert not any("Freed inventory" in k.name for k in result.kpis)
    assert any("Fresh Food" in note for note in result.limitations)
