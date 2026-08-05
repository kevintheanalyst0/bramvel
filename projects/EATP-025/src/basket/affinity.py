"""Market basket analysis: pairwise product affinity from co-occurrence
within the same transaction.

Scope decision: pairwise association rules (itemset size 2), not full
frequent-itemset mining (Apriori/FP-growth). `docs/governance/stack.md`
names no association-rule-mining library, and full itemset enumeration over
~82,000 SKUs needs one (mlxtend, etc.) that would require an ADR to add for a
`kpi-catalog.md`-adjacent but non-core need. Pairwise co-occurrence is
computed with one sparse matrix multiplication (`incidence.T @ incidence`),
already covers "product affinity" as the charter names it, and is what
`buildSankey`/`buildNetworkGraph`-style pair lists in the interface actually
render -- a triple-wise rule would have nowhere to be shown as one edge.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import sparse

from ..data import IndexMap, build_incidence_matrix

MIN_COOCCURRENCE = 2  # see README "Limitations": across 607,564 training-period baskets and
# ~82,000 SKUs, the *maximum* observed co-occurrence for any product pair is 3 -- the catalogue
# is far too large relative to basket size (4.7 lines/transaction) for any pair to recur often
# by chance, let alone by real affinity. A threshold of 5 (the original engineering default)
# leaves zero pairs for every single product; 2 is the lowest value that keeps the method
# producing anything to demonstrate, not a claim that 2 is a meaningful signal.


@dataclass(frozen=True)
class AffinityModel:
    cooccurrence: sparse.csr_matrix  # products x products, symmetric, diagonal zeroed
    item_counts: np.ndarray  # products, transactions containing the product
    product_index: IndexMap
    n_transactions: int


def fit_affinity(sales_lines: pd.DataFrame) -> AffinityModel:
    """Build the product x product co-occurrence model from transaction lines.

    One row of `sales_lines` per (transaction_number, product_key); a product
    bought more than once in the same basket counts once (incidence, not
    quantity) since affinity asks "were these two bought together", not "how
    many units".
    """
    incidence, _txn_index, product_index = build_incidence_matrix(
        sales_lines.drop_duplicates(subset=["transaction_number", "product_key"]),
        row_col="transaction_number",
        col_col="product_key",
    )
    incidence.data[:] = 1.0  # guard: incidence, not quantity, even if a dup slipped through
    cooccurrence = (incidence.T @ incidence).tocsr()
    cooccurrence.setdiag(0)
    cooccurrence.eliminate_zeros()
    item_counts = np.asarray(incidence.sum(axis=0)).ravel()
    return AffinityModel(
        cooccurrence=cooccurrence,
        item_counts=item_counts,
        product_index=product_index,
        n_transactions=incidence.shape[0],
    )


def top_affinities(model: AffinityModel, product_key: int, k: int = 5) -> pd.DataFrame:
    """Top-k products co-purchased with `product_key`, ranked by lift.

    support(A)      = item_counts[A] / n_transactions
    confidence(A->B) = count(A,B) / item_counts[A]      -- P(B | A)
    lift(A,B)        = count(A,B) * n_transactions / (item_counts[A] * item_counts[B])
                       -- > 1 means bought together more than chance.

    Returns an empty frame if `product_key` was never seen in a transaction,
    or has no co-purchase meeting `MIN_COOCCURRENCE`.
    """
    if product_key not in model.product_index.key_to_pos:
        return _empty_affinity_frame()
    row_pos = model.product_index.key_to_pos[product_key]
    row = model.cooccurrence.getrow(row_pos)
    if row.nnz == 0:
        return _empty_affinity_frame()

    partners = row.indices
    counts = row.data.astype(np.float64)
    keep = counts >= MIN_COOCCURRENCE
    if not keep.any():
        return _empty_affinity_frame()
    partners, counts = partners[keep], counts[keep]

    count_a = model.item_counts[row_pos]
    count_b = model.item_counts[partners]
    support = counts / model.n_transactions
    confidence = counts / count_a
    lift = counts * model.n_transactions / (count_a * count_b)

    order = np.argsort(-lift)[:k]
    return pd.DataFrame(
        {
            "product_key": model.product_index.pos_to_key[partners[order]],
            "cooccurrence_count": counts[order].astype(int),
            "support": support[order],
            "confidence": confidence[order],
            "lift": lift[order],
        }
    )


def _empty_affinity_frame() -> pd.DataFrame:
    return pd.DataFrame(
        columns=["product_key", "cooccurrence_count", "support", "confidence", "lift"]
    )


def basket_recommendations(
    model: AffinityModel, basket_product_keys: list[int], k: int = 5
) -> pd.DataFrame:
    """Cross-sell candidates for an in-progress basket: union the affinity
    partners of every item already in the basket, aggregate by max lift
    (the strongest single reason to add it), exclude items already in the
    basket, return the top-k.
    """
    # `.itertuples()`, not `.iterrows()`: `top_affinities` mixes an int64
    # product_key column with float64 stats columns, and `.iterrows()`
    # upcasts every row to one common dtype (float64) -- silently corrupting
    # product_key precision for the ~64-bit surrogate keys this warehouse
    # uses (beyond float64's 2^53 exact-integer range). `.itertuples()`
    # keeps each field's native Python type.
    seen = set(basket_product_keys)
    candidates: dict[int, dict] = {}
    for product_key in basket_product_keys:
        for row in top_affinities(model, product_key, k=k * 3).itertuples(index=False):
            candidate = row.product_key
            if candidate in seen:
                continue
            existing = candidates.get(candidate)
            if existing is None or row.lift > existing["lift"]:
                candidates[candidate] = {
                    "product_key": candidate,
                    "driven_by_product_key": product_key,
                    "confidence": row.confidence,
                    "lift": row.lift,
                }
    if not candidates:
        return _empty_affinity_frame().drop(columns=["support", "cooccurrence_count"])
    ranked = pd.DataFrame(candidates.values()).sort_values("lift", ascending=False)
    return ranked.head(k).reset_index(drop=True)
