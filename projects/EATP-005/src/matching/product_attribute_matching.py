"""Product category conflict detection.

Unlike customer and supplier matching, this is not a record-linkage problem
— there is exactly one `product_id` per SKU, never a duplicate row to link.
The defect (`docs/engineering/synthetic-data.md`: "contradictory master
data", 1.1%) is a disagreement between two systems' view of the same
product's category: ERP's `category` (the merchandising hierarchy) and
POS's `pos_category` (the register/tax mapping, which can drift from it).
Detecting the conflict is a straight column comparison; resolving it is
`survivorship.product_survivorship.resolve_category`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence


def find_category_conflicts(products: Sequence[Mapping]) -> list[dict]:
    """One row per product where `category` and `pos_category` disagree."""
    return [
        {
            "product_id": product["product_id"],
            "erp_category": product["category"],
            "pos_category": product["pos_category"],
        }
        for product in products
        if product["category"] != product["pos_category"]
    ]
