"""Unit tests for src/anomaly/detector.py -- pure arithmetic, no warehouse
needed.
"""

from __future__ import annotations

from eatp023_src.anomaly.detector import MIN_HISTORY_WEEKS, detect


def test_flat_history_with_a_matching_value_is_not_an_anomaly():
    history = [100.0] * MIN_HISTORY_WEEKS
    result = detect(history, 100.0)
    assert result.is_anomaly is False


def test_flat_history_with_a_large_jump_is_an_anomaly():
    history = [100.0] * MIN_HISTORY_WEEKS
    result = detect(history, 500.0)
    assert result.is_anomaly is True
    assert result.modified_z is not None
    assert result.modified_z > 0


def test_flat_history_with_a_large_drop_is_an_anomaly():
    history = [100.0] * MIN_HISTORY_WEEKS
    result = detect(history, -400.0)
    assert result.is_anomaly is True
    assert result.modified_z < 0


def test_fewer_than_min_history_weeks_never_flags_an_anomaly():
    history = [100.0] * (MIN_HISTORY_WEEKS - 1)
    result = detect(history, 10_000.0)
    assert result.is_anomaly is False
    assert result.modified_z is None
    assert result.history_weeks == MIN_HISTORY_WEEKS - 1


def test_none_values_in_history_are_excluded_from_the_baseline():
    history = [None, None, *([100.0] * MIN_HISTORY_WEEKS)]
    result = detect(history, 100.0)
    assert result.history_weeks == MIN_HISTORY_WEEKS
    assert result.is_anomaly is False


def test_noisy_but_normal_value_within_range_is_not_an_anomaly():
    history = [98.0, 102.0, 99.0, 101.0, 100.0, 97.0, 103.0, 100.0, 99.0, 101.0]
    result = detect(history, 102.5)
    assert result.is_anomaly is False


def test_higher_threshold_requires_a_bigger_deviation():
    # A flat history (all-identical values) forces the mad==0 fallback,
    # which makes any deviation infinitely large -- a real (small-variance,
    # not zero-variance) history is needed to observe threshold sensitivity.
    history = [98.0, 99.0, 100.0, 101.0, 102.0, 99.0, 100.0, 101.0, 99.0, 100.0, 101.0, 102.0]
    lenient = detect(history, 130.0, threshold=1.0)
    strict = detect(history, 130.0, threshold=30.0)
    assert lenient.is_anomaly is True
    assert strict.is_anomaly is False
