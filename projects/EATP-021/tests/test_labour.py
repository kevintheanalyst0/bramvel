"""Unit tests for src/labour.py's volume -> labour-hours translation."""

from __future__ import annotations

import pytest
from eatp021_src.labour import labour_hours_required, productivity_rate


def test_store_txn_rate_varies_by_format():
    assert productivity_rate("store_txn", "hyper") == 25.0
    assert productivity_rate("store_txn", "express") == 30.0
    assert productivity_rate("store_txn", "market") == 20.0


def test_labour_hours_required_is_volume_over_rate():
    hours = labour_hours_required(100.0, "store_txn", "hyper")
    assert hours == pytest.approx(100.0 / 25.0)


def test_warehouse_throughput_rate_varies_by_warehouse_type():
    dc = labour_hours_required(40.0, "warehouse_throughput", "distribution_centre")
    rw = labour_hours_required(40.0, "warehouse_throughput", "regional_warehouse")
    assert dc == pytest.approx(40.0 / 4.0)
    assert rw == pytest.approx(40.0 / 6.0)
    assert dc > rw  # a DC's rate is lower, so the same volume needs more hours


def test_service_case_rate_ignores_attr():
    hours = labour_hours_required(25.0, "service_case", None)
    assert hours == pytest.approx(25.0 / 2.5)


def test_unknown_series_type_raises():
    with pytest.raises(ValueError):
        productivity_rate("unknown_stream", None)


def test_unknown_attr_for_known_type_raises():
    with pytest.raises(ValueError):
        productivity_rate("store_txn", "supermega")
