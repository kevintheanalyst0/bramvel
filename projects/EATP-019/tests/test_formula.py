"""Unit tests for src/policy/formula.py -- pure polars/math, no warehouse needed."""

from __future__ import annotations

import math

import polars as pl
import pytest
from eatp019_src.policy import formula


def test_safety_stock_matches_kings_formula_by_hand():
    df = pl.DataFrame(
        {
            "weekly_demand_mean_units": [10.0],
            "weekly_demand_std_units": [2.0],
            "protection_interval_weeks_mean": [1.0],
            "protection_interval_weeks_std": [0.5],
            "service_level_z": [1.6449],  # 95%
            "on_hand_quantity": [3.0],
        }
    )
    out = formula.add_policy(df)
    expected_ss = 1.6449 * math.sqrt(1.0 * 2.0**2 + 10.0**2 * 0.5**2)
    assert out["safety_stock_units"][0] == pytest.approx(expected_ss)

    expected_rop = 10.0 * 1.0 + expected_ss
    assert out["reorder_point_units"][0] == pytest.approx(expected_rop)
    assert out["order_quantity_units"][0] == pytest.approx(expected_rop - 3.0)


def test_order_quantity_never_negative_when_on_hand_exceeds_reorder_point():
    df = pl.DataFrame(
        {
            "weekly_demand_mean_units": [1.0],
            "weekly_demand_std_units": [0.1],
            "protection_interval_weeks_mean": [1.0],
            "protection_interval_weeks_std": [0.1],
            "service_level_z": [1.0],
            "on_hand_quantity": [10_000.0],
        }
    )
    out = formula.add_policy(df)
    assert out["order_quantity_units"][0] == 0.0


def test_higher_z_yields_more_safety_stock():
    df = pl.DataFrame(
        {
            "weekly_demand_mean_units": [5.0, 5.0],
            "weekly_demand_std_units": [1.0, 1.0],
            "protection_interval_weeks_mean": [1.0, 1.0],
            "protection_interval_weeks_std": [0.3, 0.3],
            "service_level_z": [1.2816, 2.0537],  # 90% vs 98%
            "on_hand_quantity": [0.0, 0.0],
        }
    )
    out = formula.add_policy(df)
    assert out["safety_stock_units"][1] > out["safety_stock_units"][0]
