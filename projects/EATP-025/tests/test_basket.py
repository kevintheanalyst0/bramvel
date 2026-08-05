"""Unit tests for src/basket -- market basket affinity.

No warehouse needed: every fixture below is a synthetic transaction table
with a *deliberately injected* co-purchase pattern -- the real warehouse
data has essentially none (see README "Limitations": max observed
co-occurrence across 5 years is 3), so these tests prove the algorithm
itself is correct rather than relying on the real data having any signal
to detect.
"""

from __future__ import annotations

import pandas as pd
import pytest
from eatp025_src.basket.affinity import basket_recommendations, fit_affinity, top_affinities

# Large surrogate keys near BIGINT's range, deliberately -- this is the exact
# magnitude that silently loses precision if a mixed-dtype DataFrame row is
# ever read back through `.iterrows()` instead of `.itertuples()`
# (float64 only represents integers exactly up to 2**53).
PRODUCT_A = 9_060_383_673_389_345_792
PRODUCT_B = 1_664_225_759_578_187_378
PRODUCT_C = 7_402_497_484_922_438_006
PRODUCT_D = 1_234_567_890_123_456_789
PRODUCT_E = 5_555_555_555_555_555_555


@pytest.fixture
def structured_transactions() -> pd.DataFrame:
    """A and B co-occur in 8 baskets and never appear without each other --
    the strongest, unambiguous pair (highest lift). A and E also co-occur,
    in a separate set of 6 baskets, but E additionally appears alone in 4
    more baskets, which lowers E's lift below B's -- so B and E are both
    real, above-threshold partners of A, but distinguishable and ranked.
    C appears alone many times, with D exactly once -- below the
    co-occurrence floor, so C must show zero affinities.
    """
    rows = []
    for i in range(8):
        rows.append({"transaction_number": f"T{i}", "product_key": PRODUCT_A})
        rows.append({"transaction_number": f"T{i}", "product_key": PRODUCT_B})
    for i in range(6):
        rows.append({"transaction_number": f"E{i}", "product_key": PRODUCT_A})
        rows.append({"transaction_number": f"E{i}", "product_key": PRODUCT_E})
    for i in range(4):
        rows.append({"transaction_number": f"EA{i}", "product_key": PRODUCT_E})
    rows.append({"transaction_number": "T100", "product_key": PRODUCT_C})
    rows.append({"transaction_number": "T100", "product_key": PRODUCT_D})
    for i in range(20):
        rows.append({"transaction_number": f"F{i}", "product_key": PRODUCT_C})
    return pd.DataFrame(rows)


def test_affinity_partners_have_correct_confidence(structured_transactions):
    """A appears in 14 baskets total: 8 with B, 6 with E (never both) --
    confidence(A->B) = 8/14, confidence(A->E) = 6/14.
    """
    model = fit_affinity(structured_transactions)
    result = top_affinities(model, PRODUCT_A, k=2)
    by_partner = {int(row.product_key): row for row in result.itertuples(index=False)}
    assert set(by_partner) == {PRODUCT_B, PRODUCT_E}
    assert by_partner[PRODUCT_B].confidence == pytest.approx(8 / 14)
    assert by_partner[PRODUCT_B].cooccurrence_count == 8
    assert by_partner[PRODUCT_E].confidence == pytest.approx(6 / 14)
    assert by_partner[PRODUCT_E].cooccurrence_count == 6


def test_large_surrogate_keys_survive_full_precision(structured_transactions):
    """Regression test for the `.iterrows()` upcast bug: a 64-bit key this
    large would come back wrong (a different, nearby integer) if any code
    path round-tripped it through a mixed-dtype pandas row Series.
    """
    model = fit_affinity(structured_transactions)
    recs = basket_recommendations(model, [PRODUCT_A], k=1)
    # Column-first access (`recs["product_key"].iloc[0]`), not `recs.iloc[0]["product_key"]`
    # -- the latter reads a whole mixed-dtype row as one Series, the exact upcast this
    # test exists to catch (see module docstring).
    assert int(recs["product_key"].iloc[0]) == PRODUCT_B


def test_unseen_product_returns_empty(structured_transactions):
    model = fit_affinity(structured_transactions)
    result = top_affinities(model, 999, k=5)
    assert result.empty


def test_min_cooccurrence_floor_excludes_singletons(structured_transactions):
    """C and D co-occur exactly once -- below MIN_COOCCURRENCE -- so C's top
    affinities must not include D even though nothing else ever appears
    with C.
    """
    model = fit_affinity(structured_transactions)
    result = top_affinities(model, PRODUCT_C, k=5)
    assert result.empty


def test_basket_recommendations_excludes_items_already_in_basket(structured_transactions):
    recs = basket_recommendations(
        fit_affinity(structured_transactions), [PRODUCT_A, PRODUCT_B], k=5
    )
    assert PRODUCT_A not in recs["product_key"].to_numpy()
    assert PRODUCT_B not in recs["product_key"].to_numpy()
