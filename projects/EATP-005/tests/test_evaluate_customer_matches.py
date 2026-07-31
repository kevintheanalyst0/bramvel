import pytest
from eatp005_measure import evaluate_customer_matches


def test_precision_and_recall_on_synthetic_pairs(monkeypatch):
    monkeypatch.setattr(
        evaluate_customer_matches,
        "load_ground_truth_pairs",
        lambda: {("D1", "C1"), ("D2", "C2"), ("D3", "C3")},
    )
    crosswalk_rows = [
        {"source_customer_id": "C1", "golden_customer_id": "C1", "is_canonical": True},
        {"source_customer_id": "D1", "golden_customer_id": "C1", "is_canonical": False},
        {"source_customer_id": "C2", "golden_customer_id": "C2", "is_canonical": True},
        {"source_customer_id": "D2", "golden_customer_id": "C2", "is_canonical": False},
        # D3 -> C3 missed entirely (false negative).
        # D4 -> C4 predicted but not a real duplicate (false positive).
        {"source_customer_id": "D4", "golden_customer_id": "C4", "is_canonical": False},
    ]

    result = evaluate_customer_matches.evaluate(crosswalk_rows)

    assert result["true_positives"] == 2
    assert result["false_positives"] == 1
    assert result["false_negatives"] == 1
    assert result["precision"] == pytest.approx(2 / 3, abs=1e-3)
    assert result["recall"] == pytest.approx(2 / 3, abs=1e-3)


def test_perfect_match_yields_precision_and_recall_of_one(monkeypatch):
    monkeypatch.setattr(
        evaluate_customer_matches,
        "load_ground_truth_pairs",
        lambda: {("D1", "C1")},
    )
    crosswalk_rows = [
        {"source_customer_id": "D1", "golden_customer_id": "C1", "is_canonical": False},
    ]
    result = evaluate_customer_matches.evaluate(crosswalk_rows)
    assert result["precision"] == 1.0
    assert result["recall"] == 1.0
