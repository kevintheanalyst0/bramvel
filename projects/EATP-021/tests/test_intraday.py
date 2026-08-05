"""Unit tests for src/intraday.py's documented hourly-curve assumption."""

from __future__ import annotations

import pytest
from eatp021_src.intraday import distribute_daily_volume, hourly_curve


@pytest.mark.parametrize("store_format", ["hyper", "market", "express"])
def test_hourly_curve_sums_to_one(store_format):
    curve = hourly_curve(store_format)
    assert sum(curve.values()) == pytest.approx(1.0)


def test_distribute_daily_volume_sums_to_the_input():
    hours = distribute_daily_volume(1200.0, "express")
    assert sum(hours.values()) == pytest.approx(1200.0)


def test_express_and_hyper_curves_differ():
    express = hourly_curve("express")
    hyper = hourly_curve("hyper")
    assert express != hyper
    # Express should skew relatively higher in the morning commute hour.
    assert express[9] > hyper[9]
