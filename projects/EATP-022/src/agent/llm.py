"""Live-mode engine: Claude Haiku, used only when ANTHROPIC_API_KEY is set.

docs/governance/stack.md: "Prefer Haiku; use Sonnet only where task
complexity requires it" -- classifying a short business question into one
of 70 governed names, constrained by a forced tool call, is exactly that
kind of task.

The model is never free to name a metric, dimension or filter value outside
the catalog: `metric` and every filter/dimension field is a JSON Schema
`enum` built from the live registry, and `tool_choice` forces the call, so
the only possible outputs are (a) one of the governed names or (b) an
explicit ambiguous/unresolvable status. Period extraction stays with the
deterministic `parser/dates.py`, not the model -- cheaper, exactly
reproducible, and date arithmetic is not where an LLM adds value over regex.

Unlike EATP-024 (one question, no memory), this project is a conversation --
`parse_live` accepts `history`, the prior turns' resolved intents, and
replays them as plain-text user/assistant pairs so Claude can resolve
"and in Mexico?" against what "our gross margin" meant two turns ago. This
is the live path's actual advantage over the deterministic demo engine's
`conversation.py` carry-over heuristic, which only fires on a structural
filter/dimension/period signal -- Claude can additionally resolve pronouns
and looser coreference ("what about there instead?").
"""

from __future__ import annotations

import os

import anthropic

from bramvel_platform.semantic.engine.registry import Metric

from .parser.dates import parse_period
from .parser.language import detect_language
from .parser.types import ParsedQuery
from .resolver.catalog import (
    CATEGORY_VALUES,
    CHANNEL_VALUES,
    COUNTRY_VALUES,
    DIMENSION_ATTRIBUTES,
    STORE_FORMAT_VALUES,
)

MODEL = "claude-haiku-4-5"
MAX_HISTORY_TURNS = 5

_COUNTRY_CODES = sorted(set(COUNTRY_VALUES.values()))
_STORE_FORMATS = sorted(set(STORE_FORMAT_VALUES.values()))
_CHANNELS = sorted(set(CHANNEL_VALUES.values()))
_CATEGORIES = sorted(set(CATEGORY_VALUES.values()))
_DIMENSION_SPECS = [attr.spec for attr in DIMENSION_ATTRIBUTES]


def _tool_schema(metric_names: list[str]) -> dict:
    return {
        "name": "translate_question",
        "description": (
            "Translate a business question -- possibly a follow-up to earlier turns in "
            "this conversation -- into a query against the governed semantic layer, or "
            "flag it as ambiguous or unresolvable."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "enum": ["resolved", "ambiguous", "unresolvable"],
                    "description": "resolved: one catalog metric clearly matches, using this "
                    "turn's own wording or inherited from the conversation history. "
                    "ambiguous: two or more different catalog metrics could match. "
                    "unresolvable: no catalog metric or glossary term matches, and no earlier "
                    "turn in the conversation gives one to inherit either.",
                },
                "metric": {
                    "type": "string",
                    "enum": metric_names,
                    "description": "Required when status is resolved. One metric name from the "
                    "governed catalog -- either named in this turn or carried over from the "
                    "most recent resolved turn if this one is a follow-up.",
                },
                "candidate_metrics": {
                    "type": "array",
                    "items": {"type": "string", "enum": metric_names},
                    "description": "2+ candidate metric names, required when status is ambiguous.",
                },
                "unresolved_term": {
                    "type": "string",
                    "description": "The business term with no catalog match, required when status is unresolvable.",
                },
                "dimensions": {
                    "type": "array",
                    "items": {"type": "string", "enum": _DIMENSION_SPECS},
                    "description": "Attributes to group results by, e.g. asking 'by country'. "
                    "Carry over from the previous turn if this turn doesn't change them.",
                },
                "country": {"type": "string", "enum": _COUNTRY_CODES},
                "store_format": {"type": "string", "enum": _STORE_FORMATS},
                "channel": {"type": "string", "enum": _CHANNELS},
                "category": {"type": "string", "enum": _CATEGORIES},
                "private_label": {"type": "boolean"},
            },
            "required": ["status"],
            "additionalProperties": False,
        },
    }


def _build_system_prompt(registry: dict[str, Metric]) -> str:
    lines = [
        "You are Bramvel's business copilot. You translate a natural-language business "
        "question (Spanish or English) into a query against the governed semantic layer. "
        "The conversation may contain earlier turns -- each earlier assistant turn states "
        "what it resolved to, in a fixed [resolved: ...] / [ambiguous] / [unresolvable] "
        "notation, never natural prose. Use that history to resolve follow-up questions "
        'that name no metric of their own ("and in Mexico?", "what about last year?"), '
        "by inheriting the most recent resolved turn's metric and only changing what this "
        "turn actually names. You must never invent a metric, dimension or filter value "
        "outside the list below -- the tool schema enforces this with enums, but treat the "
        "constraint as absolute: if nothing in the list matches, and no earlier turn gives "
        "you something to inherit, call the tool with status unresolvable rather than "
        "picking the closest name.",
        "",
        "Governed metrics (name: display name -- domain):",
    ]
    for name, metric in sorted(registry.items(), key=lambda kv: (kv[1].domain, kv[0])):
        lines.append(f"- {name}: {metric.display_name} -- {metric.domain}")
    return "\n".join(lines)


def _history_summary(turn: ParsedQuery) -> str:
    if turn.status == "resolved":
        return (
            f"[resolved: metric={turn.metric}, dimensions={turn.dimensions}, "
            f"filters={turn.filters}, period={turn.period_label}]"
        )
    if turn.status == "ambiguous":
        return "[ambiguous -- asked the user to clarify]"
    if turn.status == "unavailable":
        return f"[unavailable: metric={turn.metric} is not computable from the warehouse]"
    return "[unresolvable -- no catalog match]"


class LiveParseError(Exception):
    """Raised on any failure of the live path; callers fall back to rule-based parsing."""


def parse_live(
    question: str,
    registry: dict[str, Metric],
    history: list[ParsedQuery] | None = None,
) -> ParsedQuery:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise LiveParseError("ANTHROPIC_API_KEY not configured")

    language = detect_language(question)
    metric_names = sorted(registry)
    tool = _tool_schema(metric_names)

    messages: list[dict] = []
    for turn in (history or [])[-MAX_HISTORY_TURNS:]:
        messages.append({"role": "user", "content": turn.question})
        messages.append({"role": "assistant", "content": _history_summary(turn)})
    messages.append({"role": "user", "content": question})

    client = anthropic.Anthropic()
    try:
        response = client.messages.create(
            model=MODEL,
            max_tokens=1024,
            system=_build_system_prompt(registry),
            tools=[tool],
            tool_choice={"type": "tool", "name": "translate_question"},
            messages=messages,
        )
    except anthropic.APIError as e:
        raise LiveParseError(f"Anthropic API call failed: {e}") from e

    tool_use = next((b for b in response.content if b.type == "tool_use"), None)
    if tool_use is None:
        raise LiveParseError("Model did not return a tool_use block")

    result = tool_use.input
    status = result.get("status")

    period = parse_period(question)
    period_start = str(period.start) if period else None
    period_end = str(period.end) if period else None
    period_label = period.label if period else None

    if status == "unresolvable":
        return ParsedQuery(
            status="unresolvable",
            question=question,
            language=language,
            mode="live",
            unresolved_term=result.get("unresolved_term", question.strip()),
        )

    if status == "ambiguous":
        candidates = result.get("candidate_metrics", [])
        labels = list(dict.fromkeys(registry[c].display_name for c in candidates if c in registry))
        options = ", ".join(f'"{label}"' for label in labels)
        if language == "es":
            clarification = (
                f"Tu pregunta podria referirse a mas de una metrica del catalogo: {options}. "
                "Cual quieres consultar?"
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
            mode="live",
            clarification=clarification,
        )

    metric_name = result.get("metric")
    if metric_name not in registry:
        raise LiveParseError(f"Model returned an ungoverned metric name: {metric_name!r}")

    metric = registry[metric_name]

    dimensions = list(result.get("dimensions", []))
    filters: dict[str, object] = {}
    if "country" in result:
        filters["geography.country_code"] = result["country"]
    if "store_format" in result:
        filters["store.store_format"] = result["store_format"]
    if "channel" in result:
        filters["sales_channel.channel_name"] = result["channel"]
    if "category" in result:
        filters["product.category"] = result["category"]
    if "private_label" in result:
        filters["product.is_private_label"] = result["private_label"]

    if metric.status == "blocked":
        return ParsedQuery(
            status="unavailable",
            question=question,
            language=language,
            mode="live",
            metric=metric_name,
            blocked_reason=metric.blocked_reason,
        )

    return ParsedQuery(
        status="resolved",
        question=question,
        language=language,
        mode="live",
        metric=metric_name,
        dimensions=dimensions,
        filters=filters,
        period_start=period_start,
        period_end=period_end,
        period_label=period_label,
    )
