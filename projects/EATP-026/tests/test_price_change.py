"""Integration tests for src/simulate/price_change.py against the built
`dev` warehouse."""

from __future__ import annotations

import pytest
from eatp026_src.simulate import data, price_change


def test_raises_for_category_without_usable_elasticity(marts_built):
    con = data.get_connection()
    try:
        with pytest.raises(ValueError, match="statistically usable"):
            price_change.run(con, "Grocery", -10)
    finally:
        con.close()


def test_price_cut_produces_ranged_kpis_that_bracket_expected(marts_built):
    con = data.get_connection()
    try:
        result = price_change.run(con, "Beverages", -10)
    finally:
        con.close()
    assert result.scenario_type == "price_change"
    margin_kpi = next(k for k in result.kpis if "Margin" in k.name)
    assert margin_kpi.value.low <= margin_kpi.value.expected <= margin_kpi.value.high
    assert result.confidence.level in {"High", "Medium", "Low"}
    assert result.trace
    assert result.recommendation


def test_fresh_food_has_no_inventory_kpis(marts_built):
    con = data.get_connection()
    try:
        categories = data.list_price_change_categories(con)
        if "Fresh Food" not in categories:
            pytest.skip("Fresh Food not usable for price_change at this warehouse")
        result = price_change.run(con, "Fresh Food", -10)
    finally:
        con.close()
    dimensions = {k.dimension for k in result.kpis}
    assert "operational" not in dimensions
    assert any("Fresh Food" in note for note in result.limitations)


def test_sensitivity_is_ranked_by_swing_in_to_dict(marts_built):
    con = data.get_connection()
    try:
        result = price_change.run(con, "Beverages", -10)
    finally:
        con.close()
    payload = result.to_dict()
    swings = [s["swing_eur"] for s in payload["sensitivity"]]
    assert swings == sorted(swings, reverse=True)
