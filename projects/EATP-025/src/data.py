"""Shared data access for EATP-025: loads identified-customer sales lines from
the warehouse (`core.fact_sales_line`, `core.dim_product`) and builds the
sparse customer x product / transaction x product structures every method
(basket, collaborative, cold-start) is built on.

`customer_key = -1` (unidentified) is excluded throughout -- docs/domains/
customer.md: "Every customer metric excludes customer_key = -1." A basket
transaction technically stays valid unidentified (docs/domains/sales.md), but
this project's three methods are all customer- or product-affinity models
that need a customer identity to act on, so unidentified lines are dropped
project-wide for consistency rather than kept in `basket` alone.
"""

from __future__ import annotations

from collections.abc import Hashable
from dataclasses import dataclass
from datetime import date
from typing import Any

import numpy as np
import pandas as pd
from scipy import sparse

SALES_LINE_COLUMNS = """
    date_key, customer_key, product_key, transaction_number, sold_quantity,
    net_sales_amount_eur
"""


def load_sales_lines(con, start: date | None = None, end: date | None = None) -> pd.DataFrame:
    """Identified-customer sales lines, optionally bounded by date_key.

    date_key is yyyymmdd (core.fact_sales_line's grain), so the bounds are
    converted to that integer form rather than joining dim_date.
    """
    clauses = ["customer_key <> -1"]
    params: list[int] = []
    if start is not None:
        clauses.append("date_key >= ?")
        params.append(int(start.strftime("%Y%m%d")))
    if end is not None:
        clauses.append("date_key <= ?")
        params.append(int(end.strftime("%Y%m%d")))
    where = " and ".join(clauses)
    return con.execute(
        f"select {SALES_LINE_COLUMNS} from core.fact_sales_line where {where}", params
    ).fetchdf()


def load_products(con) -> pd.DataFrame:
    """Current product attributes -- dim_product has one row per product_key
    (is_current is True for every row; EATP-001: the generator simulates no
    SCD2 changes for products), so no `is_current` filter is needed to avoid
    double-counting.
    """
    return con.execute(
        """
        select product_key, product_id, product_name, category, subcategory_id,
               brand_name, is_private_label, base_price_eur
        from core.dim_product
        """
    ).fetchdf()


@dataclass(frozen=True)
class IndexMap:
    """Bidirectional mapping between a warehouse key and a dense matrix row/column."""

    key_to_pos: dict[Hashable, int]
    pos_to_key: np.ndarray

    @classmethod
    def from_keys(cls, keys: Any) -> IndexMap:
        unique_keys = pd.unique(pd.Series(keys))
        pos_to_key = np.asarray(unique_keys)
        key_to_pos = {k: i for i, k in enumerate(pos_to_key)}
        return cls(key_to_pos=key_to_pos, pos_to_key=pos_to_key)

    def __len__(self) -> int:
        return len(self.pos_to_key)


def product_popularity(sales_lines: pd.DataFrame) -> pd.DataFrame:
    """Global popularity ranking, used by the popularity baseline and by the
    diversified cold-start fallback.

    Ranked by distinct customers reached, not raw units -- a handful of
    heavy repeat-buyers of one SKU (e.g. a weekly staple) would otherwise
    inflate that SKU's popularity beyond its actual reach across the
    customer base.
    """
    return (
        sales_lines.groupby("product_key")
        .agg(customers_reached=("customer_key", "nunique"), units=("sold_quantity", "sum"))
        .reset_index()
        .sort_values("customers_reached", ascending=False)
        .reset_index(drop=True)
    )


def build_incidence_matrix(
    df: pd.DataFrame, row_col: str, col_col: str, value_col: str | None = None
) -> tuple[sparse.csr_matrix, IndexMap, IndexMap]:
    """A sparse (row_col x col_col) matrix from a long-format DataFrame,
    summing `value_col` (or counting rows if None) for duplicate pairs.

    Used for both the transaction x product incidence matrix (basket) and
    the customer x product interaction matrix (collaborative) -- same shape
    of problem, different keys.
    """
    row_index = IndexMap.from_keys(df[row_col])
    col_index = IndexMap.from_keys(df[col_col])
    rows = df[row_col].map(row_index.key_to_pos).to_numpy()
    cols = df[col_col].map(col_index.key_to_pos).to_numpy()
    values = (
        np.ones(len(df), dtype=np.float32)
        if value_col is None
        else df[value_col].to_numpy(dtype=np.float32)
    )
    matrix = sparse.coo_matrix(
        (values, (rows, cols)), shape=(len(row_index), len(col_index))
    ).tocsr()
    matrix.sum_duplicates()
    return matrix, row_index, col_index
