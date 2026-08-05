"""Content-based fallback for the two cases collaborative filtering and
market basket analysis structurally cannot handle: a customer with zero
training-period purchases (no row in the interaction matrix) and a product
with zero training-period sales (no column, no co-occurrence).

Both reuse the same product attribute feature space (category, subcategory,
brand, private label, price) and cosine similarity -- the "content-based"
method the charter asks for -- pointed in two directions:

- Cold-start **customer**: no purchase to seed a query product from, so the
  fallback is popularity diversified across categories (a content
  attribute), not a single-item lookup.
- Cold-start **SKU**: has attributes but no purchase history, so its nearest
  established ("warm") products by content similarity stand in for it, and
  their known buyers become its candidate audience.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import sparse
from sklearn.neighbors import NearestNeighbors
from sklearn.preprocessing import StandardScaler

from ..data import IndexMap

PRICE_WEIGHT = 0.5  # dampens price's contribution relative to the one-hot category/
# subcategory/brand block, which otherwise dominates cosine distance by sheer column count


def build_product_features(products: pd.DataFrame) -> tuple[sparse.csr_matrix, IndexMap]:
    """Sparse (product x feature) matrix: one-hot category + subcategory +
    brand, plus scaled log-price and the private-label flag as dense tail
    columns.

    Used for genuine "similar product" lookups (cold-start SKU neighbours),
    where a shared brand is a real signal. Not used for the diversity metric
    -- see `build_diversity_features` for why.
    """
    categorical = pd.get_dummies(
        products[["category", "subcategory_id", "brand_name"]],
        dtype=np.float32,
        sparse=True,
    )
    categorical_matrix = sparse.csr_matrix(categorical.sparse.to_coo())

    price = products["base_price_eur"].fillna(products["base_price_eur"].median()).to_numpy()
    log_price = np.log1p(price).reshape(-1, 1)
    scaled_price = StandardScaler().fit_transform(log_price) * PRICE_WEIGHT
    private_label = products["is_private_label"].to_numpy(dtype=np.float32).reshape(-1, 1)

    features = sparse.hstack(
        [categorical_matrix, sparse.csr_matrix(scaled_price), sparse.csr_matrix(private_label)]
    ).tocsr()
    product_index = IndexMap.from_keys(products["product_key"])
    return features, product_index


def build_diversity_features(products: pd.DataFrame) -> tuple[sparse.csr_matrix, IndexMap]:
    """Sparse (product x category/subcategory) matrix, deliberately excluding
    brand and price.

    `build_product_features`'s ~4,100-brand one-hot block is nearly
    one-hot-per-product (brands rarely repeat across many SKUs in this
    catalogue), so cosine similarity computed on the full feature space
    reads as "near-orthogonal" for almost any two distinct products
    regardless of whether they share a category -- every list looks
    "maximally diverse" and the metric stops distinguishing anything. Category
    and subcategory are the two content attributes a recommendation list's
    "diversity" is actually meant to describe (docs/business/parameters.md's
    12 categories / 340 subcategories), so `intra_list_diversity` is computed
    on this narrower space instead.
    """
    categorical = pd.get_dummies(
        products[["category", "subcategory_id"]], dtype=np.float32, sparse=True
    )
    features = sparse.csr_matrix(categorical.sparse.to_coo())
    product_index = IndexMap.from_keys(products["product_key"])
    return features, product_index


def nearest_products(
    features: sparse.csr_matrix,
    product_index: IndexMap,
    query_product_keys: list[int],
    candidate_mask: np.ndarray | None = None,
    k: int = 5,
) -> pd.DataFrame:
    """k nearest products to each query product by cosine similarity over
    content attributes.

    `candidate_mask` restricts the neighbour pool (e.g. to products with
    training-period sales, so a new SKU's neighbours are always "warm"
    products with a known audience to borrow).
    """
    pool_positions = (
        np.arange(features.shape[0]) if candidate_mask is None else np.flatnonzero(candidate_mask)
    )
    pool = features[pool_positions]
    n_neighbors = min(k + 1, pool.shape[0])  # +1: a query product inside the pool matches itself
    model = NearestNeighbors(metric="cosine", algorithm="brute").fit(pool)

    query_positions = [
        product_index.key_to_pos[key]
        for key in query_product_keys
        if key in product_index.key_to_pos
    ]
    if not query_positions:
        return pd.DataFrame(columns=["product_key", "neighbor_product_key", "similarity"])
    distances, indices = model.kneighbors(features[query_positions], n_neighbors=n_neighbors)

    rows = []
    for row_i, query_pos in enumerate(query_positions):
        query_key = product_index.pos_to_key[query_pos]
        seen = 0
        for dist, pool_idx in zip(distances[row_i], indices[row_i], strict=True):
            neighbor_pos = pool_positions[pool_idx]
            neighbor_key = product_index.pos_to_key[neighbor_pos]
            if neighbor_key == query_key:
                continue
            rows.append(
                {
                    "product_key": query_key,
                    "neighbor_product_key": neighbor_key,
                    "similarity": 1.0 - dist,
                }
            )
            seen += 1
            if seen >= k:
                break
    return pd.DataFrame(rows)


def coldstart_customer_recommendations(
    popularity: pd.DataFrame, products: pd.DataFrame, k: int = 10
) -> pd.DataFrame:
    """Diversified popularity for a customer with no purchase history: the
    most-reached product from each category in turn (round-robin by
    category popularity rank), so a cold-start customer's first
    recommendation is not ten Grocery staples.
    """
    ranked = popularity.merge(products[["product_key", "category"]], on="product_key", how="left")
    ranked["category_rank"] = ranked.groupby("category").cumcount()
    ranked = ranked.sort_values(["category_rank", "customers_reached"], ascending=[True, False])
    return ranked.head(k)[["product_key", "category", "customers_reached", "units"]].reset_index(
        drop=True
    )


def audience_from_neighbors(
    neighbors: pd.DataFrame,
    purchasers_by_product: dict[int, np.ndarray],
    k_customers: int = 10,
) -> pd.DataFrame:
    """Aggregate one product's content-similar neighbours into a ranked
    candidate audience: every neighbour's known buyers, weighted by
    similarity and summed across neighbours.

    Split out of `coldstart_sku_recommendations` so a batch of new SKUs can
    share one `nearest_products` call (one `NearestNeighbors` fit over the
    whole warm-product pool) instead of each SKU refitting it.
    """
    if neighbors.empty:
        return pd.DataFrame(columns=["customer_key", "affinity_score"])
    # `.itertuples()`, not `.iterrows()`: mixing the int64 `neighbor_product_key`
    # column with a float64 `similarity` column would make `.iterrows()` upcast
    # every row to float64, corrupting the surrogate key's precision -- see
    # `src.basket.affinity.basket_recommendations`'s comment for the same bug.
    scores: dict[int, float] = {}
    for row in neighbors.itertuples(index=False):
        for customer_key in purchasers_by_product.get(row.neighbor_product_key, ()):  # type: ignore[arg-type]
            scores[customer_key] = scores.get(customer_key, 0.0) + row.similarity
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])[:k_customers]
    return pd.DataFrame(ranked, columns=["customer_key", "affinity_score"])


def coldstart_sku_recommendations(
    features: sparse.csr_matrix,
    product_index: IndexMap,
    new_product_key: int,
    warm_mask: np.ndarray,
    purchasers_by_product: dict[int, np.ndarray],
    k_neighbors: int = 5,
    k_customers: int = 10,
) -> pd.DataFrame:
    """Candidate customers for a single new SKU. For more than one SKU,
    prefer calling `nearest_products` once for the whole batch and
    `audience_from_neighbors` per group -- see its docstring for why.
    """
    neighbors = nearest_products(
        features, product_index, [new_product_key], candidate_mask=warm_mask, k=k_neighbors
    )
    return audience_from_neighbors(neighbors, purchasers_by_product, k_customers)
