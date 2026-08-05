"""Additive variance decomposition: current-period value minus prior-period
value for a metric, broken out by one dimension, with contributions that sum
back to the total delta by construction.

Only valid for "base"-type metrics from `bramvel_platform/semantic/registry/
*.yaml` (kpi-catalog Rule 1: base measures are additive and stored). A ratio
metric's delta cannot be split this way -- Gross Margin % moving is a mix of
a Net Sales change and a COGS change, and no single per-dimension "share of
the ratio's movement" sums back to the total without inventing a rate/mix
allocation method that isn't in `docs/catalogs/kpi-catalog.md`. Callers
(`briefing/roles.py`) therefore only ever name a base metric here --
enforced by resolving through the real registry, not assumed by convention.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import duckdb

from bramvel_platform.semantic.engine.builder import QueryRequest
from bramvel_platform.semantic.engine.registry import Metric
from bramvel_platform.semantic.engine.resolver import resolve


class NotDecomposableError(Exception):
    """Raised when asked to decompose a metric whose registry type is not
    'base' -- see module docstring.
    """


@dataclass(frozen=True)
class DimensionContribution:
    group: str
    current: float
    prior: float
    delta: float
    share_of_total_delta: float | None  # None only when total_delta == 0


@dataclass(frozen=True)
class VarianceDecomposition:
    metric: str
    dimension: str
    total_current: float
    total_prior: float
    total_delta: float
    contributions: tuple[DimensionContribution, ...]  # sorted by |delta| desc


def _dimension_column(dimension: str) -> str:
    """ "store.country_code" -> "store_country_code", the flat column alias
    `builder.py` selects dimension groups under (see its `col_alias`).
    """
    dim, column = dimension.split(".", 1)
    return f"{dim}_{column}"


def decompose(
    con: duckdb.DuckDBPyConnection,
    metric_name: str,
    dimension: str,
    current_period: tuple[str, str],
    prior_period: tuple[str, str],
    registry: dict[str, Metric],
) -> VarianceDecomposition:
    metric = registry[metric_name]
    if metric.type != "base":
        raise NotDecomposableError(
            f"{metric_name!r} is a {metric.type!r} metric -- only 'base' (additive) "
            "metrics decompose cleanly into dimension contributions that sum to the "
            "total delta. See module docstring."
        )

    col = _dimension_column(dimension)

    def _by_group(period: tuple[str, str]) -> dict[str, float]:
        request = QueryRequest(
            metric=metric_name, dimensions=[dimension], period_start=period[0], period_end=period[1]
        )
        rows = resolve(con, request, registry)
        return {row[col]: (row[metric_name] or 0.0) for row in rows}

    current_by_group = _by_group(current_period)
    prior_by_group = _by_group(prior_period)
    groups = sorted(set(current_by_group) | set(prior_by_group), key=lambda g: (g is None, g))

    contributions = []
    for group in groups:
        current = current_by_group.get(group, 0.0)
        prior = prior_by_group.get(group, 0.0)
        contributions.append(
            DimensionContribution(
                group=str(group) if group is not None else "Unknown",
                current=current,
                prior=prior,
                delta=current - prior,
                share_of_total_delta=None,
            )
        )

    total_current = sum(c.current for c in contributions)
    total_prior = sum(c.prior for c in contributions)
    total_delta = total_current - total_prior

    if total_delta:
        contributions = [
            replace(c, share_of_total_delta=c.delta / total_delta) for c in contributions
        ]
    contributions.sort(key=lambda c: abs(c.delta), reverse=True)

    return VarianceDecomposition(
        metric=metric_name,
        dimension=dimension,
        total_current=total_current,
        total_prior=total_prior,
        total_delta=total_delta,
        contributions=tuple(contributions),
    )
