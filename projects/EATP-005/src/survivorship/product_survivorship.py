"""Product category survivorship — ERP wins.

ERP is the system of record for the merchandising hierarchy:
`docs/business/parameters.md`'s 12 categories and 340 subcategories are ERP
concepts, and `dim_product`'s Type 2 history is already reconstructed from
ERP's monthly snapshots (`stg_erp__product`). POS's `pos_category` exists
for register/tax mapping, not merchandising, and is the one that drifts —
the generator's injected "contradictory master data" defect
(`docs/engineering/synthetic-data.md`) is always POS diverging from ERP,
never the reverse. There is no ambiguity to weigh: ERP always wins.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ResolvedCategory:
    resolved_category: str
    winning_source: str
    has_conflict: bool


def resolve_category(erp_category: str, pos_category: str) -> ResolvedCategory:
    return ResolvedCategory(
        resolved_category=erp_category,
        winning_source="erp",
        has_conflict=erp_category != pos_category,
    )
