"""Supplier golden-record survivorship.

`matching.supplier_matching.build_supplier_crosswalk` elects the cluster
member with the higher OTIF rate as the golden supplier — the one attribute
that signals reliability the way CRM signals authority for customers or ERP
signals authority for product category. This module resolves the one
attribute that tie-break doesn't cover: which address text survives when a
matched cluster's members disagree.

No duplicate suppliers exist in the generated data today — `Faker.unique.
company()` in `bramvel_platform/source_systems/entities/supplier.py` makes
every `supplier_name` unique by construction, and no defect injector targets
suppliers (`bramvel_platform/source_systems/README.md`). This rule is
therefore unexercised in practice; it exists so the matching engine's output
has a defined, tested resolution path, per the charter's "Supplier
deduplication" scope item and matching customer/product to the same
documented-and-tested standard.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class ResolvedSupplierAddress:
    golden_address: str
    winning_source_id: str


def resolve_supplier_address(candidates: Sequence[Mapping]) -> ResolvedSupplierAddress:
    """Prefer the cluster member with the most complete address (longest
    non-null value) — a defensible generic tie-break absent any source-
    system precedence signal."""
    best = max(candidates, key=lambda supplier: len(supplier.get("address") or ""))
    return ResolvedSupplierAddress(
        golden_address=best["address"], winning_source_id=best["supplier_id"]
    )
