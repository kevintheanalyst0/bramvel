"""Extends column lineage into the semantic layer (EATP-002): which
`core` fact.column feeds which certified metric.

Reuses `bramvel_platform.semantic.engine.registry.load_registry` directly
(a first-party package, not another project's `src/`) rather than
re-parsing `bramvel_platform/semantic/registry/*.yaml` -- one parser for the
registry format, same as every other consumer of it (the query engine, the
Power BI exporter).

Three metric shapes need three different lineage strategies:

  base/ratio  a term's `expression` is always one of a handful of
              mechanical shapes (`SUM(col)`, `COUNT(DISTINCT col)`,
              `COUNT(col)`, optionally `FILTER (WHERE col ...)`) -- the same
              vocabulary `bramvel_platform/semantic/exporters/powerbi.py`
              already pattern-matches to emit DAX. A regex over that small,
              closed vocabulary is exact, not a heuristic.
  alias       a pure rename (ADR-008) -- the edge is metric -> metric, and
              the aliased metric's own edges are already in the graph.
  computed    a bespoke Python function in `engine/computed.py`, assembled
              dynamically (f-string SQL) rather than declared -- not
              statically parseable the way a registry expression or a dbt
              model's compiled SQL is. Lineage here is table-level only
              (which `core.fact_*`/`core.dim_*` tables the function reads,
              found by walking its call graph within `computed.py`), a
              documented limitation (see this project's README), not a full
              column-level trace.
"""

from __future__ import annotations

import inspect
import re
from dataclasses import dataclass

from bramvel_platform.semantic.engine import computed as computed_module
from bramvel_platform.semantic.engine.registry import Metric, load_registry

_AGG_COLUMN_RE = re.compile(
    r"\b(?:SUM|COUNT|AVG|MIN|MAX)\s*\(\s*(?:DISTINCT\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\)"
)
_FILTER_COLUMN_RE = re.compile(r"FILTER\s*\(\s*WHERE\s+([A-Za-z_][A-Za-z0-9_]*)")
_TABLE_RE = re.compile(r"\bcore\.(fact_[a-z_]+|dim_[a-z_]+)\b")
_CALL_RE = re.compile(r"\b([a-z_][a-z0-9_]*)\s*\(\s*con\b")


@dataclass(frozen=True)
class MetricEdge:
    metric: str
    fact: str | None
    column: str | None  # None for a computed (table-level) or alias edge
    note: str | None = None


def _columns_in_expression(expression: str) -> set[str]:
    columns = set(_AGG_COLUMN_RE.findall(expression))
    columns.update(_FILTER_COLUMN_RE.findall(expression))
    return columns


def _computed_tables(function_name: str, *, _seen: set[str] | None = None) -> set[str]:
    """Every `core.fact_*`/`core.dim_*` table a computed-metric function
    reads, following calls to other functions in the same module (e.g.
    `days_of_inventory` -> `inventory_turnover` -> `average_inventory_value`).
    """
    seen = _seen if _seen is not None else set()
    if function_name in seen:
        return set()
    seen.add(function_name)

    func = getattr(computed_module, function_name, None)
    if func is None:
        return set()
    source = inspect.getsource(func)

    tables = set(_TABLE_RE.findall(source))
    for called in set(_CALL_RE.findall(source)):
        if called != function_name and hasattr(computed_module, called):
            tables |= _computed_tables(called, _seen=seen)
    return tables


def metric_edges(metric: Metric) -> list[MetricEdge]:
    if metric.type == "alias":
        return [
            MetricEdge(
                metric=metric.name, fact=None, column=None, note=f"alias_of:{metric.alias_of}"
            )
        ]

    if metric.type == "computed":
        tables = sorted(_computed_tables(metric.computed or metric.name))
        if not tables:
            return [
                MetricEdge(
                    metric=metric.name,
                    fact=None,
                    column=None,
                    note="computed metric: no core table reference found in engine/computed.py",
                )
            ]
        return [
            MetricEdge(
                metric=metric.name, fact=table, column=None, note="computed (table-level only)"
            )
            for table in tables
        ]

    edges: list[MetricEdge] = []
    for term in (*metric.terms, *metric.numerator, *metric.denominator):
        columns = _columns_in_expression(term.expression)
        if not columns:
            edges.append(
                MetricEdge(
                    metric=metric.name,
                    fact=term.fact,
                    column=None,
                    note=f"no column extracted from expression: {term.expression!r}",
                )
            )
            continue
        for column in columns:
            edges.append(MetricEdge(metric=metric.name, fact=term.fact, column=column))
    return edges


def all_metric_edges() -> list[MetricEdge]:
    registry = load_registry()
    edges: list[MetricEdge] = []
    for metric in registry.values():
        if not metric.is_available:
            continue
        edges.extend(metric_edges(metric))
    return edges
