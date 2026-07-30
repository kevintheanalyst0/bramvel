"""Ties catalog_parser + the semantic registry + governance + lineage
together into one browsable catalog: a `CatalogEntry` per metric, everything
the app/API needs to display without re-joining these four sources itself.

Built by iterating the semantic registry (ADR-008: it is the one place a
metric's implementation lives), enriched with the matching kpi-catalog.md row
for its human-readable formula. `tests/test_store.py` asserts this produces
exactly one entry per catalog row — the acceptance criterion "every metric in
the markdown appears in the catalog" is a coverage property tested there and
in `drift.py`, not something this module re-checks at runtime.
"""

from __future__ import annotations

from dataclasses import dataclass

from bramvel_platform.semantic.engine.registry import Metric, load_registry
from eatp003.catalog_parser import CatalogRow, parse_catalog
from eatp003.governance import GovernanceRecord, load_governance
from eatp003.lineage import Lineage, resolve_lineage


@dataclass(frozen=True)
class CatalogEntry:
    name: str
    display_name: str
    domain: str
    grain: str
    formula: str
    formula_annotation: str
    notes: str
    status: str  # "available" | "blocked"
    blocked_reason: str | None
    owner: str
    certification_status: str
    review_date: str
    lineage: Lineage

    def matches(self, query: str) -> bool:
        q = query.lower().strip()
        if not q:
            return True
        haystack = " ".join(
            [self.display_name, self.domain, self.owner, self.formula, self.notes]
        ).lower()
        return q in haystack


class CatalogStore:
    def __init__(self, entries: list[CatalogEntry]):
        self._entries = entries

    @property
    def entries(self) -> list[CatalogEntry]:
        return list(self._entries)

    def get(self, name: str) -> CatalogEntry | None:
        return next((e for e in self._entries if e.name == name), None)

    def search(
        self,
        query: str = "",
        domain: str | None = None,
        owner: str | None = None,
        certification_status: str | None = None,
    ) -> list[CatalogEntry]:
        results = self._entries
        if domain:
            results = [e for e in results if e.domain == domain]
        if owner:
            results = [e for e in results if e.owner == owner]
        if certification_status:
            results = [e for e in results if e.certification_status == certification_status]
        if query:
            results = [e for e in results if e.matches(query)]
        return results

    def domains(self) -> list[str]:
        return sorted({e.domain for e in self._entries})

    def owners(self) -> list[str]:
        return sorted({e.owner for e in self._entries})


def _entry_for(
    metric: Metric, row: CatalogRow | None, gov: GovernanceRecord, registry: dict[str, Metric]
) -> CatalogEntry:
    return CatalogEntry(
        name=metric.name,
        display_name=metric.display_name,
        domain=metric.domain,
        grain=metric.grain,
        formula=row.formula if row else "",
        formula_annotation=row.formula_annotation if row else "",
        notes=metric.notes or (row.notes if row else "") or "",
        status=metric.status,
        blocked_reason=metric.blocked_reason,
        owner=gov.owner,
        certification_status=gov.certification_status,
        review_date=gov.review_date,
        lineage=resolve_lineage(metric.name, registry),
    )


def build_store(
    catalog_rows: list[CatalogRow] | None = None,
    registry: dict[str, Metric] | None = None,
    governance: dict[str, GovernanceRecord] | None = None,
) -> CatalogStore:
    catalog_rows = catalog_rows if catalog_rows is not None else parse_catalog()
    registry = registry if registry is not None else load_registry()
    governance = governance if governance is not None else load_governance()

    rows_by_key = {(row.domain, row.display_name): row for row in catalog_rows}

    entries = []
    for name, metric in registry.items():
        gov = governance.get(name)
        if gov is None:
            raise KeyError(
                f"No governance record for metric {name!r} — run "
                "`eatp003.cli bootstrap-governance` before building the store."
            )
        row = rows_by_key.get((metric.domain, metric.display_name))
        entries.append(_entry_for(metric, row, gov, registry))

    entries.sort(key=lambda e: (e.domain, e.display_name))
    return CatalogStore(entries)
