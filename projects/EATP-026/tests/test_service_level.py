"""Integration tests for src/simulate/service_level.py against the built
`dev` warehouse."""

from __future__ import annotations

import pytest
from eatp026_src.simulate import data, service_level


def test_raises_for_category_with_no_inventory_chain(marts_built):
    con = data.get_connection()
    try:
        with pytest.raises(ValueError, match="replenishment_policy"):
            service_level.run(con, "Fresh Food", 0.98)
    finally:
        con.close()


def test_raises_for_out_of_range_target(marts_built):
    con = data.get_connection()
    try:
        with pytest.raises(ValueError, match=r"between 0\.5 and 0\.999"):
            service_level.run(con, "Household", 1.5)
    finally:
        con.close()


def test_raising_target_costs_more_safety_stock_on_average(marts_built):
    con = data.get_connection()
    try:
        result = service_level.run(con, "Household", 0.995)
    finally:
        con.close()
    inventory_kpi = next(k for k in result.kpis if k.dimension == "operational")
    # Raising toward the ceiling should, on average, require non-negative extra safety stock.
    assert inventory_kpi.value.expected >= 0


def test_achieved_service_level_kpi_is_a_fraction(marts_built):
    con = data.get_connection()
    try:
        result = service_level.run(con, "Household", 0.98)
    finally:
        con.close()
    risk_kpi = next(k for k in result.kpis if k.dimension == "risk")
    assert 0 <= risk_kpi.value.low <= 1
    assert 0 <= risk_kpi.value.high <= 1
