"""Customer record matching — deterministic on email/phone, probabilistic on
name/address, per EATP-005's charter.

Two independent deterministic passes (phone, email) catch the generator's
actual duplicate-customer defect (`docs/engineering/synthetic-data.md`: CRM
vs. e-commerce registrations sharing phone/address/name, with a deliberately
"messy" email). A probabilistic pass on name + address similarity is the
required safety net for duplicates that share neither a clean phone nor a
recoverable email — it is blocked by country and surname initial to keep the
comparison count tractable, and scored with `rapidfuzz` (ADR-013).

Every match is reduced to a golden customer via union-find, so a customer
matched by more than one signal (e.g. both phone and email) still resolves
to a single cluster.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations

from eatp005_matching.blocking import UnionFind, normalize_email, normalize_phone, normalize_text
from rapidfuzz import fuzz

_PROBABILISTIC_NAME_THRESHOLD = 92.0
_PROBABILISTIC_ADDRESS_THRESHOLD = 85.0
_PROBABILISTIC_COMBINED_THRESHOLD = 90.0


@dataclass(frozen=True)
class MatchedPair:
    left_id: str
    right_id: str
    method: str  # "deterministic_phone" | "deterministic_email" | "probabilistic"
    matched_on: str
    confidence: float


def _group_by(customers: Sequence[Mapping], key_fn) -> dict[str, list[Mapping]]:
    groups: dict[str, list[Mapping]] = defaultdict(list)
    for customer in customers:
        key = key_fn(customer)
        if key:
            groups[key].append(customer)
    return groups


def find_deterministic_phone_pairs(customers: Sequence[Mapping]) -> list[MatchedPair]:
    """Block by normalized phone. Within a block of >1, confirm with an
    exact match on normalized name — guards against two unrelated people
    coincidentally sharing a phone number."""
    pairs = []
    for group in _group_by(customers, lambda c: normalize_phone(c["phone"])).values():
        if len(group) < 2:
            continue
        for left, right in combinations(group, 2):
            if normalize_text(left["customer_name"]) == normalize_text(right["customer_name"]):
                pairs.append(
                    MatchedPair(
                        left["customer_id"],
                        right["customer_id"],
                        method="deterministic_phone",
                        matched_on="phone,name",
                        confidence=1.0,
                    )
                )
    return pairs


def find_deterministic_email_pairs(customers: Sequence[Mapping]) -> list[MatchedPair]:
    """Block by normalized email — recovers the two "messy" email variants
    that survive lowercasing and trimming (see `blocking.normalize_email`)."""
    pairs = []
    for group in _group_by(customers, lambda c: normalize_email(c["email"])).values():
        if len(group) < 2:
            continue
        for left, right in combinations(group, 2):
            pairs.append(
                MatchedPair(
                    left["customer_id"],
                    right["customer_id"],
                    method="deterministic_email",
                    matched_on="email",
                    confidence=1.0,
                )
            )
    return pairs


def _probabilistic_block_key(customer: Mapping) -> str:
    name = normalize_text(customer["customer_name"])
    surname_initial = name.split(" ")[-1][:1] if name else ""
    return f"{customer['country_code']}:{surname_initial}"


def find_probabilistic_pairs(
    customers: Sequence[Mapping], already_matched: Iterable[str] = ()
) -> list[MatchedPair]:
    """Block by country + surname initial, then score name and address
    similarity with `rapidfuzz`. A pair matches only when both the name and
    the address clear their own threshold AND the combined score clears a
    higher bar — three checks tuned against the generator's ground truth so
    precision stays above the charter's 0.98 floor."""
    already_matched = set(already_matched)
    candidates = [c for c in customers if c["customer_id"] not in already_matched]
    pairs = []
    for group in _group_by(candidates, _probabilistic_block_key).values():
        if len(group) < 2:
            continue
        for left, right in combinations(group, 2):
            name_score = fuzz.token_sort_ratio(
                normalize_text(left["customer_name"]), normalize_text(right["customer_name"])
            )
            if name_score < _PROBABILISTIC_NAME_THRESHOLD:
                continue
            address_score = fuzz.token_sort_ratio(
                normalize_text(left["address"]), normalize_text(right["address"])
            )
            if address_score < _PROBABILISTIC_ADDRESS_THRESHOLD:
                continue
            combined = (name_score + address_score) / 2
            if combined < _PROBABILISTIC_COMBINED_THRESHOLD:
                continue
            pairs.append(
                MatchedPair(
                    left["customer_id"],
                    right["customer_id"],
                    method="probabilistic",
                    matched_on="name,address",
                    confidence=round(combined / 100, 4),
                )
            )
    return pairs


def match_customers(customers: Sequence[Mapping]) -> list[MatchedPair]:
    """Run every matching stage and return every pair found. Callers cluster
    the result with `build_crosswalk`."""
    phone_pairs = find_deterministic_phone_pairs(customers)
    email_pairs = find_deterministic_email_pairs(customers)
    deterministic_ids = {p.left_id for p in phone_pairs + email_pairs} | {
        p.right_id for p in phone_pairs + email_pairs
    }
    probabilistic_pairs = find_probabilistic_pairs(customers, already_matched=deterministic_ids)
    return phone_pairs + email_pairs + probabilistic_pairs


def _best_evidence_for(customer_id: str, pairs: Sequence[MatchedPair]) -> MatchedPair:
    candidates = [p for p in pairs if customer_id in (p.left_id, p.right_id)]
    return max(candidates, key=lambda p: p.confidence)


def build_crosswalk(customers: Sequence[Mapping], pairs: Sequence[MatchedPair]) -> list[dict]:
    """Cluster every matched pair with union-find, elect the earliest-
    registered member of each cluster as the golden (canonical) customer,
    and return one audit row per touched customer_id.

    Customers with no match at all never appear in the result — the
    warehouse treats absence from the crosswalk as "not a duplicate."
    """
    if not pairs:
        return []

    union_find = UnionFind()
    for pair in pairs:
        union_find.union(pair.left_id, pair.right_id)

    touched_ids = {p.left_id for p in pairs} | {p.right_id for p in pairs}
    registration_date = {c["customer_id"]: c["registration_date"] for c in customers}

    members_by_root: dict[str, list[str]] = defaultdict(list)
    for customer_id in touched_ids:
        members_by_root[union_find.find(customer_id)].append(customer_id)

    rows = []
    for members in members_by_root.values():
        # Tie-break on customer_id when registration dates are equal (the
        # duplicate's date is always >= the canonical's by construction, but
        # can tie against it after HISTORY_END clipping) — natural keys are
        # assigned sequentially at creation, so the lower id is still the
        # earlier-created record.
        golden_id = min(members, key=lambda cid: (registration_date[cid], cid))
        for customer_id in members:
            is_canonical = customer_id == golden_id
            if is_canonical:
                method, matched_on, confidence = "canonical", "-", 1.0
            else:
                evidence = _best_evidence_for(customer_id, pairs)
                method, matched_on, confidence = (
                    evidence.method,
                    evidence.matched_on,
                    evidence.confidence,
                )
            rows.append(
                {
                    "source_customer_id": customer_id,
                    "golden_customer_id": golden_id,
                    "is_canonical": is_canonical,
                    "match_method": method,
                    "matched_on": matched_on,
                    "match_confidence": confidence,
                }
            )
    return rows
