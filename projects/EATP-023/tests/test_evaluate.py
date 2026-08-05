"""Verifies the labelled-sample evaluation (src/anomaly/evaluate.py) is
deterministic and produces the false positive rate / recall this project's
README states -- the charter's "Anomaly detection has a stated false
positive rate on a labelled sample" acceptance criterion.
"""

from __future__ import annotations

from eatp023_src.anomaly.evaluate import run_evaluation


def test_evaluation_is_deterministic_for_a_fixed_seed():
    first = run_evaluation(seed=20250101, n_series=50)
    second = run_evaluation(seed=20250101, n_series=50)
    assert first == second


def test_false_positive_rate_is_low_and_recall_is_reasonable():
    result = run_evaluation()
    assert result.n_points_scored > 0
    # A robust MAD/z=3.5 default should rarely fire on unshocked weeks...
    assert result.false_positive_rate < 0.10
    # ...while still catching most of the deliberately injected shocks.
    assert result.recall > 0.60


def test_a_much_lower_threshold_catches_more_but_flags_more_too():
    lenient = run_evaluation(threshold=1.5)
    strict = run_evaluation(threshold=3.5)
    assert lenient.recall >= strict.recall
    assert lenient.false_positive_rate >= strict.false_positive_rate
