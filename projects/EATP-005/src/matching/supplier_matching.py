"""Supplier deduplication — probabilistic matching on name and address.

There is no deterministic key for suppliers (no shared phone/email/tax-id
field in the generated source), so this is entirely a probabilistic pass:
block by country, score name and address similarity with `rapidfuzz`
(ADR-013). Same shape as the probabilistic stage of customer matching, kept
as a separate function because the source has no deterministic-key stage to
share with it.

`docs/engineering/synthetic-data.md` injects no duplicate-supplier defect —
`bramvel_platform/source_systems/entities/supplier.py` draws every
`supplier_name` from `Faker.unique.company()`, so at the generator's current
behaviour this engine is expected to find zero or near-zero matches. It is
still built to the same standard as customer matching (per the charter's
scope) and evaluated empirically, never against a ground truth file — see
`bramvel_platform/source_systems/README.md`.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from itertools import combinations

from eatp005_matching.blocking import UnionFind, normalize_text
from eatp005_matching.customer_matching import MatchedPair
from rapidfuzz import fuzz

_NAME_THRESHOLD = 90.0
_ADDRESS_THRESHOLD = 80.0
_COMBINED_THRESHOLD = 88.0


def find_supplier_pairs(suppliers: Sequence[Mapping]) -> list[MatchedPair]:
    blocks: dict[str, list[Mapping]] = defaultdict(list)
    for supplier in suppliers:
        blocks[supplier["country"]].append(supplier)

    pairs = []
    for group in blocks.values():
        if len(group) < 2:
            continue
        for left, right in combinations(group, 2):
            name_score = fuzz.token_sort_ratio(
                normalize_text(left["supplier_name"]), normalize_text(right["supplier_name"])
            )
            if name_score < _NAME_THRESHOLD:
                continue
            address_score = fuzz.token_sort_ratio(
                normalize_text(left["address"]), normalize_text(right["address"])
            )
            if address_score < _ADDRESS_THRESHOLD:
                continue
            combined = (name_score + address_score) / 2
            if combined < _COMBINED_THRESHOLD:
                continue
            pairs.append(
                MatchedPair(
                    left["supplier_id"],
                    right["supplier_id"],
                    method="probabilistic",
                    matched_on="name,address",
                    confidence=round(combined / 100, 4),
                )
            )
    return pairs


def build_supplier_crosswalk(
    suppliers: Sequence[Mapping], pairs: Sequence[MatchedPair]
) -> list[dict]:
    """Same clustering shape as `customer_matching.build_crosswalk`; the
    golden supplier is the one with the higher OTIF rate (more reliable
    delivery history), a tie-break supplier matching has no equivalent of
    since suppliers carry no registration date."""
    if not pairs:
        return []

    union_find = UnionFind()
    for pair in pairs:
        union_find.union(pair.left_id, pair.right_id)

    touched_ids = {p.left_id for p in pairs} | {p.right_id for p in pairs}
    otif_rate = {s["supplier_id"]: s["otif_rate"] for s in suppliers}

    members_by_root: dict[str, list[str]] = defaultdict(list)
    for supplier_id in touched_ids:
        members_by_root[union_find.find(supplier_id)].append(supplier_id)

    rows = []
    for members in members_by_root.values():
        golden_id = max(members, key=lambda sid: otif_rate[sid])
        for supplier_id in members:
            is_canonical = supplier_id == golden_id
            if is_canonical:
                method, matched_on, confidence = "canonical", "-", 1.0
            else:
                evidence = max(
                    (p for p in pairs if supplier_id in (p.left_id, p.right_id)),
                    key=lambda p: p.confidence,
                )
                method, matched_on, confidence = (
                    evidence.method,
                    evidence.matched_on,
                    evidence.confidence,
                )
            rows.append(
                {
                    "source_supplier_id": supplier_id,
                    "golden_supplier_id": golden_id,
                    "is_canonical": is_canonical,
                    "match_method": method,
                    "matched_on": matched_on,
                    "match_confidence": confidence,
                }
            )
    return rows
