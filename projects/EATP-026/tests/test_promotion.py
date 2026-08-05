"""Integration tests for src/simulate/promotion.py against the built `dev`
warehouse."""

from __future__ import annotations

import pytest
from eatp026_src.simulate import data, promotion


def test_raises_for_unknown_category(marts_built):
    con = data.get_connection()
    try:
        with pytest.raises(ValueError, match="promotional_lift"):
            promotion.run(con, "Not A Category", 2)
    finally:
        con.close()


def test_promo_weeks_are_rounded_to_at_least_one(marts_built):
    con = data.get_connection()
    try:
        result = promotion.run(con, "Grocery", 0.2)
    finally:
        con.close()
    assert result.lever["promo_weeks"] == 1


def test_margin_kpi_range_is_ordered(marts_built):
    con = data.get_connection()
    try:
        result = promotion.run(con, "Grocery", 3)
    finally:
        con.close()
    margin_kpi = next(k for k in result.kpis if k.dimension == "financial")
    assert margin_kpi.value.low <= margin_kpi.value.expected <= margin_kpi.value.high


def test_fresh_food_has_no_inventory_kpi(marts_built):
    con = data.get_connection()
    try:
        result = promotion.run(con, "Fresh Food", 2)
    finally:
        con.close()
    assert not any(k.dimension == "risk" for k in result.kpis)
