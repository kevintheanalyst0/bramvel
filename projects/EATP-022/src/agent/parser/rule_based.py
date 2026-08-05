"""The demo-mode engine: deterministic, no external call, always available.

This is the engine the eval set in ../../evals/ actually measures -- it is
what "works completely without ANTHROPIC_API_KEY" (the charter's acceptance
criterion) means for the *translation* step, as opposed to the app's
scenario library, which is what that same criterion means for instant,
zero-computation example answers in the UI. Both paths only ever return
numbers computed by the governed semantic layer -- see ../../README.md
"Design decisions" for why the two coexist.
"""

from __future__ import annotations

from bramvel_platform.semantic.engine.registry import Metric

from ..resolver.resolve import resolve_dimension_filters, resolve_metric
from .dates import parse_period
from .language import detect_language
from .types import ParsedQuery


def parse_rule_based(question: str, registry: dict[str, Metric]) -> ParsedQuery:
    language = detect_language(question)
    result = resolve_metric(question, registry)
    dimensions, filters = resolve_dimension_filters(question)
    period = parse_period(question)
    period_start = str(period.start) if period else None
    period_end = str(period.end) if period else None
    period_label = period.label if period else None

    if result.status == "unresolvable":
        return ParsedQuery(
            status="unresolvable",
            question=question,
            language=language,
            mode="demo",
            unresolved_term=result.unresolved_term,
        )

    if result.status == "ambiguous":
        unique_labels = list(dict.fromkeys(c.label for c in result.candidates))
        options = ", ".join(f'"{label}"' for label in unique_labels)
        if language == "es":
            clarification = (
                f"Tu pregunta podría referirse a más de una métrica del catálogo: {options}. "
                "¿Cuál quieres consultar?"
            )
        else:
            clarification = (
                f"Your question could match more than one catalog metric: {options}. "
                "Which one do you mean?"
            )
        return ParsedQuery(
            status="ambiguous",
            question=question,
            language=language,
            mode="demo",
            clarification=clarification,
        )

    if result.status == "unavailable":
        return ParsedQuery(
            status="unavailable",
            question=question,
            language=language,
            mode="demo",
            metric=result.metric,
            blocked_reason=result.blocked_reason,
        )

    return ParsedQuery(
        status="resolved",
        question=question,
        language=language,
        mode="demo",
        metric=result.metric,
        dimensions=dimensions,
        filters=filters,
        period_start=period_start,
        period_end=period_end,
        period_label=period_label,
    )
