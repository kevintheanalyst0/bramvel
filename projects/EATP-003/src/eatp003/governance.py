"""Ownership, certification status and change history for every metric.

Neither `docs/catalogs/kpi-catalog.md` nor the semantic registry names a
per-metric owner or a certification workflow — no such concept exists in
either source of truth. This module is the governance layer the charter asks
for, backed by its own small dataset (`data/governance.yaml`) keyed by the
semantic registry's metric `name` — the one identifier guaranteed unique
across the whole catalog (`load_registry` raises on a duplicate).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml

from bramvel_platform.semantic.engine.registry import Metric

GOVERNANCE_FILE = Path(__file__).resolve().parent / "data" / "governance.yaml"

# Domain -> owning business unit, from docs/catalogs/glossary.md's
# "Business unit" list (Commercial, Operations, Supply Chain, Finance, IT, HR)
# — no document names a more specific owner per metric than this.
DOMAIN_OWNERS: dict[str, str] = {
    "sales": "Commercial",
    "customer": "Commercial",
    "customer_service": "Operations",
    "inventory": "Supply Chain",
    "procurement": "Supply Chain",
    "logistics": "Supply Chain",
    "finance": "Finance",
    "hr": "HR",
}

CERTIFIED = "certified"
BLOCKED = "blocked"


@dataclass(frozen=True)
class ChangeEvent:
    date: str
    change: str
    reason: str


@dataclass(frozen=True)
class GovernanceRecord:
    owner: str
    certification_status: str
    review_date: str
    change_history: tuple[ChangeEvent, ...] = field(default_factory=tuple)


def default_owner(domain: str) -> str:
    return DOMAIN_OWNERS[domain]


def default_certification_status(metric: Metric) -> str:
    """Mirrors the registry's own available/blocked split (EATP-002) rather
    than inventing a third state — a metric the warehouse cannot compute
    cannot be certified, full stop.
    """
    return CERTIFIED if metric.is_available else BLOCKED


def _record_from_raw(raw: dict) -> GovernanceRecord:
    return GovernanceRecord(
        owner=raw["owner"],
        certification_status=raw["certification_status"],
        review_date=raw["review_date"],
        change_history=tuple(ChangeEvent(**e) for e in raw.get("change_history", [])),
    )


def load_governance(path: Path = GOVERNANCE_FILE) -> dict[str, GovernanceRecord]:
    if not path.exists():
        return {}
    raw = yaml.safe_load(path.read_text()) or {}
    return {name: _record_from_raw(entry) for name, entry in raw.items()}


def save_governance(records: dict[str, GovernanceRecord], path: Path = GOVERNANCE_FILE) -> None:
    serializable = {
        name: {
            "owner": record.owner,
            "certification_status": record.certification_status,
            "review_date": record.review_date,
            "change_history": [asdict(e) for e in record.change_history],
        }
        for name, record in sorted(records.items())
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(serializable, sort_keys=False, allow_unicode=True))


def bootstrap(
    registry: dict[str, Metric],
    existing: dict[str, GovernanceRecord] | None = None,
    as_of: str = "",
) -> dict[str, GovernanceRecord]:
    """Fills in a default governance record for every registry metric that
    doesn't already have one. Never touches a metric that already has a
    record: re-running this after a manual edit (a reassigned owner, a
    re-certification) must not erase that history — the whole point of a
    change_history field is that it survives regeneration.
    """
    if not as_of:
        from datetime import date

        as_of = date.today().isoformat()

    records = dict(existing or {})
    for name, metric in registry.items():
        if name in records:
            continue
        records[name] = GovernanceRecord(
            owner=default_owner(metric.domain),
            certification_status=default_certification_status(metric),
            review_date=as_of,
            change_history=(
                ChangeEvent(
                    date=as_of,
                    change="initial certification",
                    reason=(
                        "EATP-003 catalog build. Certification status taken from the "
                        "metric's availability in the semantic registry (EATP-002); "
                        "owner assigned from its domain's business unit "
                        "(docs/catalogs/glossary.md) — no per-metric owner exists in "
                        "any other document."
                    ),
                ),
            ),
        )
    return records
