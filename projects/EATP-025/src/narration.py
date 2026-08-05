"""Live-mode enrichment: Claude Haiku rewrites a card's already-computed
`recommended_action` into a short, natural-language pitch -- never asked to
invent a product, customer, score, or number that isn't already on the card.

Demo mode (no `ANTHROPIC_API_KEY`) always has a real answer without this
module: `recommended_action` and `basis` are plain text computed by
`src.cards.build_card` from the fitted models, not placeholders waiting to
be filled in. This module only makes that text read less like a template.
"""

from __future__ import annotations

import os

MODEL = "claude-haiku-4-5"  # docs/governance/stack.md: "Prefer Haiku; use Sonnet only where
# task complexity requires it." Rewriting one already-computed sentence needs no more.

SYSTEM_PROMPT = (
    "You write one short, concrete sentence for a retail merchandising dashboard card. "
    "You are given the exact facts already computed by a recommendation model -- a method, "
    "a product, a customer or audience, a confidence percentage, an expected impact in EUR, "
    "and the statistical basis for the recommendation. Rewrite the recommended action in "
    "plain, natural business language a category manager would read in two seconds. "
    "Do not invent any number, product, or customer not given to you. Do not add a number "
    "that isn't in the facts. One sentence, no preamble."
)


def narrate_card(card: dict) -> tuple[str, str]:
    """Returns (text, mode) -- mode is "live" or "demo" so the caller can
    show which one actually ran, even if a live call fails and falls back.
    """
    if os.environ.get("ANTHROPIC_API_KEY"):
        try:
            return _narrate_live(card), "live"
        except Exception:
            pass  # fall through to the deterministic text -- always correct, never blocks the UI
    return card["recommended_action"], "demo"


def _narrate_live(card: dict) -> str:
    import anthropic

    client = anthropic.Anthropic()
    facts = (
        f"method={card['method']}, product={card['product_display']}, "
        f"customer_or_audience={card['customer_display']}, "
        f"confidence_pct={card['confidence_pct']}, "
        f"expected_impact_eur={card['expected_impact_eur']}, "
        f"priority={card['priority']}, basis={card['basis']}, "
        f"current_recommended_action={card['recommended_action']}"
    )
    response = client.messages.create(
        model=MODEL,
        max_tokens=120,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": facts}],
    )
    return response.content[0].text.strip()
