"""Unit tests for src/simulate/formulas.py -- pure math, no warehouse needed."""

from __future__ import annotations

import math

import numpy as np
from eatp026_src.simulate import formulas


def test_constant_elasticity_quantity_ratio_at_zero_change_is_one():
    assert formulas.constant_elasticity_quantity_ratio(0, -0.5) == 1.0


def test_constant_elasticity_quantity_ratio_price_cut_raises_quantity_for_negative_beta():
    ratio = formulas.constant_elasticity_quantity_ratio(-10, -1.0)
    assert ratio > 1.0


def test_margin_at_price_change_matches_hand_calc():
    new_price, new_qty, new_margin = formulas.margin_at_price_change(
        price_change_pct=10, beta_price=-1.0, price_eur=10.0, quantity=100.0, unit_cost_eur=6.0
    )
    assert new_price == 11.0
    expected_qty = 100.0 * (1.1**-1.0)
    assert new_qty == expected_qty
    assert new_margin == (11.0 - 6.0) * expected_qty


def test_kings_safety_stock_matches_hand_calc():
    ss = formulas.kings_safety_stock(
        weekly_demand_mean=10.0,
        weekly_demand_std=2.0,
        protection_interval_weeks_mean=1.0,
        protection_interval_weeks_std=0.5,
        service_level_z=1.6449,
    )
    expected = 1.6449 * math.sqrt(1.0 * 2.0**2 + 10.0**2 * 0.5**2)
    assert ss == expected


def test_order_up_to_level_adds_expected_demand_and_safety_stock():
    level = formulas.order_up_to_level(
        weekly_demand_mean=10.0, protection_interval_weeks_mean=2.0, safety_stock=5.0
    )
    assert level == 25.0


def test_simulate_periodic_review_no_stockouts_when_order_up_to_covers_peak_demand():
    demand = np.full(10, 5.0)
    result = formulas.simulate_periodic_review(demand, review_weeks=1, order_up_to=10.0)
    assert result.stockout_weeks == 0
    assert result.achieved_service_level == 1.0


def test_simulate_periodic_review_stockout_when_order_up_to_is_zero():
    demand = np.full(5, 5.0)
    result = formulas.simulate_periodic_review(demand, review_weeks=1, order_up_to=0.0)
    assert result.stockout_weeks == 5
    assert result.achieved_service_level == 0.0


def test_z_for_service_level_is_standard_normal_quantile():
    assert formulas.z_for_service_level(0.5) == 0.0
    assert formulas.z_for_service_level(0.975) > 1.9


def test_confidence_from_significance_high_when_very_significant_and_plausible():
    level, _ = formulas.confidence_from_significance(0.001, is_plausible=True)
    assert level == "High"


def test_confidence_from_significance_low_when_implausible_regardless_of_p_value():
    level, _ = formulas.confidence_from_significance(0.0001, is_plausible=False)
    assert level == "Low"


def test_confidence_from_significance_medium_band():
    level, _ = formulas.confidence_from_significance(0.03, is_plausible=True)
    assert level == "Medium"
