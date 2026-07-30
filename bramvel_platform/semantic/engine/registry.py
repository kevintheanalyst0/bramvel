"""Loads bramvel_platform/semantic/registry/*.yaml into typed metric definitions.

One registry entry per metric in docs/catalogs/kpi-catalog.md. A metric is one
of four shapes:

  base     one value = sum of signed terms (each term its own fact + aggregate
           SQL expression). Covers plain measures and additive compounds
           (e.g. Gross Profit = Net Sales - COGS) alike.
  ratio    numerator terms / denominator terms, each combined and aggregated
           independently before dividing — never an average of ratios.
  alias    a pure rename of another metric (e.g. Finance "Revenue" = Net Sales).
  computed a bespoke Python function in engine.computed, for logic that
           doesn't reduce to a single grouped aggregate query (period-over-
           period comparisons, snapshot-diff turnover, top-N concentration).

A term may set `snapshot: latest`, meaning: within the filtered date range,
first pick the latest date_key per group, then aggregate only those rows.
This is how semi-additive metrics (stock levels, headcount) are resolved
without ever summing across time.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

REGISTRY_DIR = Path(__file__).resolve().parent.parent / "registry"


@dataclass(frozen=True)
class DimJoin:
    alias: str
    dim: str
    fk: str

    @property
    def dim_key_column(self) -> str:
        """The dimension's own surrogate key column, e.g. dim_employee -> employee_key."""
        return self.dim.removeprefix("dim_") + "_key"


@dataclass(frozen=True)
class Term:
    fact: str
    expression: str
    sign: str = "+"
    snapshot: str | None = None  # None | "latest"


@dataclass(frozen=True)
class Metric:
    name: str
    display_name: str
    domain: str
    grain: str
    status: str  # "available" | "blocked"
    type: str | None = None  # "base" | "ratio" | "alias" | "computed"
    blocked_reason: str | None = None
    terms: tuple[Term, ...] = field(default_factory=tuple)
    numerator: tuple[Term, ...] = field(default_factory=tuple)
    denominator: tuple[Term, ...] = field(default_factory=tuple)
    requires_dims: tuple[DimJoin, ...] = field(default_factory=tuple)
    alias_of: str | None = None
    computed: str | None = None
    semi_additive: bool = False
    snapshot_key: str | None = None
    notes: str | None = None

    @property
    def is_available(self) -> bool:
        return self.status == "available"


def _term(raw: dict) -> Term:
    return Term(
        fact=raw["fact"],
        expression=raw["expression"],
        sign=raw.get("sign", "+"),
        snapshot=raw.get("snapshot"),
    )


def _dim_join(raw: dict) -> DimJoin:
    return DimJoin(alias=raw["alias"], dim=raw["dim"], fk=raw["fk"])


def _metric(raw: dict) -> Metric:
    return Metric(
        name=raw["name"],
        display_name=raw["display_name"],
        domain=raw["domain"],
        grain=raw["grain"],
        status=raw["status"],
        type=raw.get("type"),
        blocked_reason=raw.get("blocked_reason"),
        terms=tuple(_term(t) for t in raw.get("terms", [])),
        numerator=tuple(_term(t) for t in raw.get("numerator", [])),
        denominator=tuple(_term(t) for t in raw.get("denominator", [])),
        requires_dims=tuple(_dim_join(d) for d in raw.get("requires_dims", [])),
        alias_of=raw.get("alias_of"),
        computed=raw.get("computed"),
        semi_additive=raw.get("semi_additive", False),
        snapshot_key=raw.get("snapshot_key"),
        notes=raw.get("notes"),
    )


def load_registry(registry_dir: Path = REGISTRY_DIR) -> dict[str, Metric]:
    """All metrics across every domain YAML file, keyed by metric name.

    Raises ValueError on a duplicate metric name — the catalog's "one name
    per metric" rule is enforced here, not just documented.
    """
    metrics: dict[str, Metric] = {}
    for path in sorted(registry_dir.glob("*.yaml")):
        raw_entries = yaml.safe_load(path.read_text()) or []
        for raw in raw_entries:
            metric = _metric(raw)
            if metric.name in metrics:
                raise ValueError(f"Duplicate metric name {metric.name!r} in {path.name}")
            metrics[metric.name] = metric
    return metrics
