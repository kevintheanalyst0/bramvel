"""Orchestrator: picks the demo (rule-based) or live (Claude Haiku) engine,
then -- for a resolved question -- executes the translated query against
EATP-002's semantic engine and packages the result with the governed
citation the charter requires (metric definition + data as-of date).
"""

from __future__ import annotations

import os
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
from bramvel_platform.semantic.engine.registry import Metric, load_registry
from bramvel_platform.semantic.engine.resolver import UnknownMetricError
from bramvel_platform.semantic.engine.resolver import resolve as engine_resolve

from ..resolver.catalog import load_formula_text
from .llm import LiveParseError, parse_live
from .rule_based import parse_rule_based
from .types import ParsedQuery

__all__ = ["AnswerResult", "ParsedQuery", "answer", "parse"]


def parse(question: str, registry: dict[str, Metric] | None = None) -> ParsedQuery:
    """The one entry point every caller uses. Live mode is attempted only
    when ANTHROPIC_API_KEY is configured; any failure there (network,
    malformed tool call, an ungoverned metric name) falls back to the
    rule-based engine rather than failing the question outright -- a
    question always gets an answer, a refusal or a clarification, never an
    exception.
    """
    registry = registry or load_registry()
    if os.environ.get("ANTHROPIC_API_KEY"):
        try:
            return parse_live(question, registry)
        except LiveParseError:
            pass
    return parse_rule_based(question, registry)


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
    """Several `computed`-type metrics in the semantic engine (active
    customers, retention, EBITDA, inventory turnover, ...) hard-require
    period_start/period_end -- their grain is "period", per kpi-catalog.md,
    and the engine has no other way to bound the window. A question that
    names such a metric with no period phrase ("what is our headcount?")
    still deserves an answer, so this defaults to the current year rather
    than surfacing a Python exception -- the default is stated in the
    period_label, never silently absorbed into the number.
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
    registry: dict[str, Metric] | None = None,
) -> AnswerResult:
    registry = registry or load_registry()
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
