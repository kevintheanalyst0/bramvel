"""Collaborative filtering via matrix factorization (`TruncatedSVD`).

`docs/governance/stack.md` names scikit-learn as "the default for tabular
problems" and lists no dedicated implicit-feedback library (e.g. `implicit`)
-- adding one would need an ADR for a project whose charter never asked for
online-scale serving. `TruncatedSVD` on the (customer x product) implicit
interaction matrix is the standard lightweight substitute: it factorises the
same sparse matrix an ALS-based implicit-feedback model would, just without
that model's confidence weighting -- documented as a limitation in the
README, not hidden.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import sparse
from sklearn.decomposition import TruncatedSVD

from ..data import IndexMap, build_incidence_matrix

N_COMPONENTS = 32  # engineering default: enough latent taste dimensions for 12 categories x
# 340 subcategories of real variation, small enough that TruncatedSVD's randomized solver
# stays fast at this data volume (see README's "Design decisions" for the measured
# explained-variance tradeoff at 16/32/64).
RANDOM_STATE = 42


@dataclass(frozen=True)
class CollaborativeModel:
    user_factors: np.ndarray  # customers x N_COMPONENTS
    item_factors: np.ndarray  # products x N_COMPONENTS
    interactions: sparse.csr_matrix  # customers x products, raw (for seen-item exclusion)
    customer_index: IndexMap
    product_index: IndexMap
    explained_variance_ratio: float


def fit_collaborative(
    sales_lines: pd.DataFrame, n_components: int = N_COMPONENTS
) -> CollaborativeModel:
    """Fit on log1p(units purchased) per (customer, product) in the training window.

    log1p dampens the small number of customer/SKU pairs with very high
    repeat-buy counts (e.g. weekly staples) so they don't dominate the
    factorisation -- a standard implicit-feedback preprocessing step.
    """
    pairs = sales_lines.groupby(["customer_key", "product_key"], as_index=False)[
        "sold_quantity"
    ].sum()
    interactions, customer_index, product_index = build_incidence_matrix(
        pairs, row_col="customer_key", col_col="product_key", value_col="sold_quantity"
    )
    interactions.data = np.log1p(interactions.data)

    n_components = min(n_components, min(interactions.shape) - 1)
    svd = TruncatedSVD(n_components=n_components, random_state=RANDOM_STATE)
    user_factors = svd.fit_transform(interactions).astype(np.float32)
    item_factors = svd.components_.T.astype(np.float32)

    return CollaborativeModel(
        user_factors=user_factors,
        item_factors=item_factors,
        interactions=interactions,
        customer_index=customer_index,
        product_index=product_index,
        explained_variance_ratio=float(svd.explained_variance_ratio_.sum()),
    )


def recommend_top_k(
    model: CollaborativeModel,
    customer_keys: list[int],
    k: int = 10,
    batch_size: int = 500,
) -> pd.DataFrame:
    """Top-k unseen products per customer, batched so no single dense score
    matrix larger than (batch_size x n_products) is ever materialised --
    scoring every known customer at once would be a
    len(customer_index) x len(product_index) dense float32 array (tens of
    GB at this warehouse's cardinality).

    Customers not seen in training are silently skipped -- callers route
    cold-start customers to `src.coldstart` instead, this function has no
    signal for them (their row does not exist in `interactions`).
    """
    known = [c for c in customer_keys if c in model.customer_index.key_to_pos]
    rows: list[dict] = []
    for start in range(0, len(known), batch_size):
        batch = known[start : start + batch_size]
        positions = np.array([model.customer_index.key_to_pos[c] for c in batch])
        scores = model.user_factors[positions] @ model.item_factors.T  # batch x n_products
        seen = model.interactions[positions].toarray() > 0
        scores[seen] = -np.inf
        top_pos = np.argpartition(-scores, kth=min(k, scores.shape[1] - 1), axis=1)[:, :k]
        for row_i, customer_key in enumerate(batch):
            candidate_pos = top_pos[row_i]
            candidate_scores = scores[row_i, candidate_pos]
            order = np.argsort(-candidate_scores)
            for rank, idx in enumerate(order, start=1):
                pos = candidate_pos[idx]
                if not np.isfinite(scores[row_i, pos]):
                    continue  # fewer than k unseen products scored positively
                rows.append(
                    {
                        "customer_key": customer_key,
                        "rank": rank,
                        "product_key": int(model.product_index.pos_to_key[pos]),
                        "score": float(scores[row_i, pos]),
                    }
                )
    return pd.DataFrame(rows, columns=["customer_key", "rank", "product_key", "score"])
