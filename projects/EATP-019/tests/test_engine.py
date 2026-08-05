"""Unit tests for src/simulation/engine.py -- pure numpy, no warehouse needed."""

from __future__ import annotations

import numpy as np
from eatp019_src.simulation import engine


def test_never_stocking_out_when_order_up_to_covers_constant_demand():
    weekly_demand = np.full(52, 3.0)
    result = engine.simulate(weekly_demand, review_weeks=1, order_up_to_level=3.0)
    assert result.stockout_weeks == 0
    assert result.achieved_service_level == 1.0


def test_always_stocking_out_when_order_up_to_level_is_zero():
    weekly_demand = np.full(10, 5.0)
    result = engine.simulate(weekly_demand, review_weeks=1, order_up_to_level=0.0)
    assert result.stockout_weeks == 10
    assert result.achieved_service_level == 0.0


def test_longer_review_period_depletes_stock_between_reviews():
    # order_up_to_level covers one week of demand, but review happens
    # every 4 weeks -- weeks 2-4 of each cycle must stock out.
    weekly_demand = np.full(8, 2.0)
    result = engine.simulate(weekly_demand, review_weeks=4, order_up_to_level=2.0)
    assert result.stockout_weeks == 6  # weeks 2,3,4 of each 4-week cycle, x2 cycles


def test_avg_on_hand_units_is_nonnegative_and_bounded_by_order_up_to():
    rng = np.random.default_rng(0)
    weekly_demand = rng.poisson(2.0, size=104).astype(float)
    result = engine.simulate(weekly_demand, review_weeks=1, order_up_to_level=5.0)
    assert 0.0 <= result.avg_on_hand_units <= 5.0


def test_weeks_simulated_matches_input_length():
    weekly_demand = np.zeros(17)
    result = engine.simulate(weekly_demand, review_weeks=1, order_up_to_level=1.0)
    assert result.weeks_simulated == 17
