"""Shapes a raw recommendation (method, customer, product, score) into the
"intelligent card" `docs/governance/visualization-guide.md` assigns this
project: expected impact, confidence level, estimated revenue impact,
recommended action, priority.

Design decision -- confidence is method-native, not one formula:
- Market basket: the association rule's own `confidence` (P(B|A)), an actual
  conditional probability from the training data.
- Everything else (collaborative filtering's SVD score, content-based
  cosine similarity): no method here outputs a calibrated probability, so
  confidence is the item's **rank-based share of its own candidate list**
  (rank 1 of k -> highest). Documented plainly in the README rather than
  dressed up as a probability it is not.

Expected revenue impact = confidence x the product's own `base_price_eur`
(`docs/catalogs/conformed-dimensions.md`'s `dim_product` attribute) -- "if
this customer converts at the rate this confidence implies, this is the
incremental line value." A transparent, explainable proxy for business
impact, not an invented figure: both factors are real, and the formula
itself is stated here and in the README, never hidden inside a model.
"""

from __future__ import annotations

from dataclasses import dataclass

CONFIDENCE_HIGH = 0.66
CONFIDENCE_MEDIUM = 0.33


@dataclass(frozen=True)
class Card:
    method: str
    customer_id: str
    customer_display: str
    product_id: str
    product_display: str
    rank: int
    confidence_pct: float
    confidence_level: str
    expected_impact_eur: float
    recommended_action: str
    priority: str
    basis: str  # one line naming the concrete evidence, for the app's "why" panel


def confidence_level(confidence_pct: float) -> str:
    fraction = confidence_pct / 100
    if fraction >= CONFIDENCE_HIGH:
        return "High"
    if fraction >= CONFIDENCE_MEDIUM:
        return "Medium"
    return "Low"


def rank_based_confidence(rank: int, k: int) -> float:
    """Rank 1 of k -> 100%, rank k of k -> closer to 0% -- a relative
    ordering signal, not a calibrated probability. See module docstring.
    """
    if k <= 1:
        return 100.0
    return round(100.0 * (1.0 - (rank - 1) / k), 1)


def priority_from_rank(rank: int, k: int) -> str:
    """Top third of a method's own candidate list -> High, middle third ->
    Medium, rest -> Low. Relative to that list, not an absolute EUR
    threshold -- see README's "Design decisions" for why an absolute
    threshold would be an invented figure at this dataset's scale.
    """
    share = rank / max(k, 1)
    if share <= 1 / 3:
        return "High"
    if share <= 2 / 3:
        return "Medium"
    return "Low"


def build_card(
    *,
    method: str,
    customer_id: str,
    customer_display: str,
    product_id: str,
    product_display: str,
    base_price_eur: float,
    rank: int,
    k: int,
    recommended_action: str,
    basis: str,
    rule_confidence_pct: float | None = None,
) -> Card:
    confidence_pct = (
        round(rule_confidence_pct * 100, 1)
        if rule_confidence_pct is not None
        else rank_based_confidence(rank, k)
    )
    return Card(
        method=method,
        customer_id=customer_id,
        customer_display=customer_display,
        product_id=product_id,
        product_display=product_display,
        rank=rank,
        confidence_pct=confidence_pct,
        confidence_level=confidence_level(confidence_pct),
        expected_impact_eur=round((confidence_pct / 100) * base_price_eur, 2),
        recommended_action=recommended_action,
        priority=priority_from_rank(rank, k),
        basis=basis,
    )
