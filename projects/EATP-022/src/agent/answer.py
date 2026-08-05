"""Executes a resolved `ParsedQuery` against EATP-002's semantic engine and
packages the result with the governed citation the charter requires (metric
definition + data as-of date). Adapted from EATP-024's `src/parser/parser.py`
`answer()` -- same engine call, same period-default policy, same citation
shape; the multi-turn orchestration that calls this lives in
`conversation.py`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import duckdb

from bramvel_platform.lib.parameters import CURRENT_DATE_FOR_ANALYSIS
from bramvel_platform.semantic.engine.builder import (
    MetricNotAvailableError,
    QueryRequest,
    SemiAdditiveError,
    UnknownDimensionError,
)
from bramvel_platform.semantic.engine.registry import Metric
from bramvel_platform.semantic.engine.resolver import UnknownMetricError
from bramvel_platform.semantic.engine.resolver import resolve as engine_resolve

from .parser.types import ParsedQuery
from .resolver.catalog import load_formula_text

__all__ = ["AnswerResult", "answer"]


@dataclass(frozen=True)
class AnswerResult:
    """The final, citable answer -- or the reason there isn't one."""

    status: str  # "resolved" | "ambiguous" | "unresolvable" | "unavailable" | "error"
    parsed: ParsedQuery
    rows: list[dict] = field(default_factory=list)
    metric_display_name: str | None = None
    formula: str | None = None
    notes: str | None = None
    period_label: str | None = None
    as_of_date: str = str(CURRENT_DATE_FOR_ANALYSIS)
    error: str | None = None


def _effective_period(
    metric: Metric, parsed: ParsedQuery
) -> tuple[str | None, str | None, str | None]:
    """Several `computed`-type metrics in the semantic engine (Active
    Customers, Headcount, EBITDA, Retention Rate %, ...) hard-require
    period_start/period_end -- their grain is "period", per
    docs/catalogs/kpi-catalog.md. A question that names such a metric with
    no period phrase still deserves an answer, so this defaults to the
    current year rather than surfacing a Python exception -- the default is
    always stated in the citation, never silently absorbed into the number.
    """
    if parsed.period_start:
        return parsed.period_start, parsed.period_end, parsed.period_label
    if "period" not in metric.grain:
        return None, None, None
    year = CURRENT_DATE_FOR_ANALYSIS.year
    return (
        str(date(year, 1, 1)),
        str(CURRENT_DATE_FOR_ANALYSIS),
        f"{year} (default -- no period stated)",
    )


def answer(
    con: duckdb.DuckDBPyConnection,
    parsed: ParsedQuery,
    registry: dict[str, Metric],
) -> AnswerResult:
    if parsed.status != "resolved":
        return AnswerResult(status=parsed.status, parsed=parsed)

    metric = registry[parsed.metric]
    period_start, period_end, period_label = _effective_period(metric, parsed)
    request = QueryRequest(
        metric=parsed.metric,
        dimensions=parsed.dimensions,
        filters=parsed.filters,
        period_start=period_start,
        period_end=period_end,
    )
    try:
        rows = engine_resolve(con, request, registry)
    except (
        UnknownMetricError,
        MetricNotAvailableError,
        SemiAdditiveError,
        UnknownDimensionError,
    ) as e:
        return AnswerResult(status="error", parsed=parsed, error=str(e))

    formulas = load_formula_text()
    return AnswerResult(
        status="resolved",
        parsed=parsed,
        rows=rows,
        metric_display_name=metric.display_name,
        formula=formulas.get(metric.display_name),
        notes=metric.notes,
        period_label=period_label,
        as_of_date=str(CURRENT_DATE_FOR_ANALYSIS),
    )
