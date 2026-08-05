"""Tests for src/simulate/chain.py's dispatcher."""

from __future__ import annotations

import pytest
from eatp026_src.simulate import chain, data


def test_run_scenario_dispatches_to_every_type_and_stamps_as_of_date(marts_built):
    con = data.get_connection()
    try:
        for scenario_type, category, lever in [
            ("price_change", "Beverages", -10),
            ("promotion", "Grocery", 2),
            ("service_level", "Household", 0.98),
            ("assortment", "Household", 50),
        ]:
            result = chain.run_scenario(con, scenario_type, category, lever)
            assert result.as_of_date
            assert result.scenario_type == scenario_type
    finally:
        con.close()


def test_unknown_scenario_type_raises_scenario_error(marts_built):
    con = data.get_connection()
    try:
        with pytest.raises(chain.ScenarioError):
            chain.run_scenario(con, "not_a_type", "Beverages", -10)
    finally:
        con.close()


def test_bad_category_raises_scenario_error_not_value_error(marts_built):
    """ScenarioError is a ValueError subclass, but callers (the FastAPI
    layer) match on ScenarioError specifically to turn it into a 400."""
    con = data.get_connection()
    try:
        with pytest.raises(chain.ScenarioError):
            chain.run_scenario(con, "price_change", "Grocery", -10)
    finally:
        con.close()
