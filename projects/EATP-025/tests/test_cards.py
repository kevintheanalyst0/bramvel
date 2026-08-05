"""Unit tests for src/cards -- shaping a raw recommendation into the
"intelligent card" the interface renders.
"""

from __future__ import annotations

import pytest
from eatp025_src.cards import (
    build_card,
    confidence_level,
    priority_from_rank,
    rank_based_confidence,
)


def test_rank_based_confidence_top_rank_is_full():
    assert rank_based_confidence(1, k=10) == 100.0


def test_rank_based_confidence_decreases_with_rank():
    assert (
        rank_based_confidence(10, k=10)
        < rank_based_confidence(5, k=10)
        < rank_based_confidence(1, k=10)
    )


def test_rank_based_confidence_handles_k_of_one():
    assert rank_based_confidence(1, k=1) == 100.0


def test_confidence_level_buckets():
    assert confidence_level(90) == "High"
    assert confidence_level(50) == "Medium"
    assert confidence_level(10) == "Low"


def test_priority_from_rank_buckets():
    assert priority_from_rank(1, k=9) == "High"
    assert priority_from_rank(5, k=9) == "Medium"
    assert priority_from_rank(9, k=9) == "Low"


def test_build_card_uses_rank_based_confidence_by_default():
    card = build_card(
        method="collaborative_filtering",
        customer_id="C1",
        customer_display="C1",
        product_id="P1",
        product_display="P1",
        base_price_eur=10.0,
        rank=1,
        k=10,
        recommended_action="do X",
        basis="because Y",
    )
    assert card.confidence_pct == 100.0
    assert card.expected_impact_eur == pytest.approx(10.0)
    assert card.priority == "High"


def test_build_card_uses_rule_confidence_when_given():
    card = build_card(
        method="market_basket",
        customer_id="C1",
        customer_display="C1",
        product_id="P1",
        product_display="P1",
        base_price_eur=10.0,
        rank=1,
        k=5,
        recommended_action="do X",
        basis="because Y",
        rule_confidence_pct=0.25,
    )
    assert card.confidence_pct == 25.0
    assert card.expected_impact_eur == pytest.approx(2.5)
    assert card.confidence_level == "Low"
