"""Multi-turn conversation state and orchestration -- the layer this
project adds on top of the single-question translation engine in
`parser/` and `resolver/` (see `__init__.py` for why that engine is a
self-contained adaptation of EATP-024's, not an import of it).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import UTC, datetime

import duckdb

from bramvel_platform.semantic.engine.registry import Metric, load_registry

from .answer import AnswerResult, answer
from .llm import LiveParseError, parse_live
from .parser.dates import parse_period
from .parser.rule_based import parse_rule_based
from .parser.types import ParsedQuery
from .resolver.resolve import resolve_dimension_filters

__all__ = ["ConversationState", "ConversationTurn", "orchestrate_turn"]


@dataclass(frozen=True)
class ConversationTurn:
    question: str
    parsed: ParsedQuery
    result: AnswerResult
    followup: bool = False
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


@dataclass
class ConversationState:
    session_id: str
    turns: list[ConversationTurn] = field(default_factory=list)

    def last_resolved(self) -> ConversationTurn | None:
        for turn in reversed(self.turns):
            if turn.parsed.status == "resolved":
                return turn
        return None

    def history(self) -> list[ParsedQuery]:
        return [t.parsed for t in self.turns]


def _apply_followup_context(
    question: str, parsed: ParsedQuery, state: ConversationState
) -> tuple[ParsedQuery, bool]:
    """When the bare question names no metric of its own (status
    `unresolvable`) but does carry a filter, dimension or period signal, and
    a previous turn resolved a metric, treat this as a refinement of that
    metric -- "and in Mexico?" after "What is our gross margin?" should not
    require repeating "gross margin".

    Deliberately conservative: a bare unresolvable question with *no*
    structural signal at all stays unresolvable, never silently assumed to
    continue the previous topic. Guessing the topic is exactly the
    "confident wrong number" failure mode the charter warns against --
    inheriting a metric is only safe when the question demonstrably refers
    back to something (a country, a period, a "by X"), not just because a
    conversation happens to be underway. This only runs for the demo
    (rule-based) engine; live mode does the equivalent resolution itself,
    with the fuller context of the conversation history -- see llm.py.
    """
    if parsed.mode != "demo" or parsed.status != "unresolvable":
        return parsed, False

    previous = state.last_resolved()
    if previous is None:
        return parsed, False

    dimensions, filters = resolve_dimension_filters(question)
    period = parse_period(question)
    if not dimensions and not filters and period is None:
        return parsed, False

    merged_dimensions = dimensions or list(previous.parsed.dimensions)
    merged_filters = {**previous.parsed.filters, **filters}
    if period is not None:
        period_start, period_end, period_label = str(period.start), str(period.end), period.label
    else:
        period_start = previous.parsed.period_start
        period_end = previous.parsed.period_end
        period_label = previous.parsed.period_label

    followup_parsed = ParsedQuery(
        status="resolved",
        question=question,
        language=parsed.language,
        mode=parsed.mode,
        metric=previous.parsed.metric,
        dimensions=merged_dimensions,
        filters=merged_filters,
        period_start=period_start,
        period_end=period_end,
        period_label=period_label,
    )
    return followup_parsed, True


def orchestrate_turn(
    con: duckdb.DuckDBPyConnection,
    state: ConversationState,
    question: str,
    registry: dict[str, Metric] | None = None,
    mode: str | None = None,
) -> ConversationTurn:
    """The one entry point every caller (app, evals) uses to advance a
    conversation by one turn. Appends the resulting turn to `state` and
    returns it.

    `mode` forces the engine: `"demo"` always uses the rule-based path,
    `"live"` always uses Claude Haiku (raising `LiveParseError` if no key is
    configured). `None` (the app's default) auto-detects from
    `ANTHROPIC_API_KEY`, falling back to demo on any live failure --
    evals/run_eval.py passes an explicit mode instead, so its "demo" and
    "--live" numbers each measure one engine, never whichever the
    environment happened to select.
    """
    registry = registry or load_registry()

    if mode == "demo":
        parsed = parse_rule_based(question, registry)
    elif mode == "live":
        parsed = parse_live(question, registry, history=state.history())
    elif os.environ.get("ANTHROPIC_API_KEY"):
        try:
            parsed = parse_live(question, registry, history=state.history())
        except LiveParseError:
            parsed = parse_rule_based(question, registry)
    else:
        parsed = parse_rule_based(question, registry)

    parsed, followup = _apply_followup_context(question, parsed, state)
    result = answer(con, parsed, registry)
    turn = ConversationTurn(question=question, parsed=parsed, result=result, followup=followup)
    state.turns.append(turn)
    return turn
