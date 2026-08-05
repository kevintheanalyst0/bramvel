"""Matches natural-language spans to governed catalog entities.

Two failure modes are kept distinct on purpose, per the charter's acceptance
criteria:

  UNRESOLVABLE  no catalog entry comes close enough to guess safely --
                reported back naming the unresolved term, never silently
                dropped or approximated to the nearest metric.
  AMBIGUOUS     two or more genuinely different metrics score within
                AMBIGUITY_MARGIN of each other -- a clarifying question is
                returned instead of picking the top score arbitrarily.

A third outcome, UNAVAILABLE, is not a resolution failure at all: the
question named a real catalog metric that EATP-002's registry marks
`status: blocked` (the underlying warehouse doesn't carry what the formula
needs). That is surfaced with the registry's own `blocked_reason`, not
treated the same as a term nobody could find.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass, field

from bramvel_platform.semantic.engine.registry import Metric

from .catalog import (
    CATEGORY_VALUES,
    CHANNEL_VALUES,
    COUNTRY_VALUES,
    DIMENSION_ATTRIBUTES,
    PRIVATE_LABEL_PHRASES,
    STORE_FORMAT_VALUES,
    DimAttr,
)
from .terms import METRIC_TERMS

MIN_FUZZY_SCORE = 0.60
# Characters of matched-phrase-length difference below which two candidates
# are "too close to call". 1, not 2: a margin of 2 falsely flagged "average
# ticket" (14 chars) as ambiguous against "transactions" (12 chars) merely
# because the longer question happened to also contain the word
# "transactions" -- a coincidental, low-specificity match, not a genuine
# competing reading. 1 still catches real ties (e.g. "inventory turnover"
# vs "employee turnover", both direct 1-char-apart phrase hits).
AMBIGUITY_MARGIN = 1

_GROUP_BY_TRIGGERS = ("by ", "per ", "por ", "desglosad")


def normalize(text: str) -> str:
    """Lowercase, strip accents, collapse whitespace -- makes "país" and
    "pais", "México" and "mexico" compare equal without a second dictionary
    entry for every accented variant.
    """
    decomposed = unicodedata.normalize("NFKD", text.lower())
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", stripped).strip()


@dataclass(frozen=True)
class Candidate:
    kind: str  # "metric"
    key: str  # registry metric name
    label: str  # display_name, for messages
    score: int  # length of the matched phrase


@dataclass(frozen=True)
class ResolutionResult:
    status: str  # "resolved" | "ambiguous" | "unresolvable" | "unavailable"
    metric: str | None = None
    candidates: tuple[Candidate, ...] = field(default_factory=tuple)
    unresolved_term: str | None = None
    blocked_reason: str | None = None


def _canonical_target(name: str, registry: dict[str, Metric]) -> str:
    """Follows `alias_of` to the metric that actually owns the formula, so
    e.g. Finance's `revenue` (alias of `net_sales`) and a hypothetical direct
    hit on `net_sales` are recognised as the same answer, not a false
    ambiguity between two differently-named metrics.
    """
    metric = registry.get(name)
    seen = {name}
    while metric is not None and metric.type == "alias" and metric.alias_of not in seen:
        seen.add(metric.alias_of)
        name = metric.alias_of
        metric = registry.get(name)
    return name


def _all_phrases(registry: dict[str, Metric]) -> dict[str, list[str]]:
    """metric name -> every phrase (both languages, plus the display name) it
    can be matched against.
    """
    phrases: dict[str, list[str]] = {}
    for name, metric in registry.items():
        terms = METRIC_TERMS.get(name, {})
        combined = [metric.display_name, *terms.get("en", ()), *terms.get("es", ())]
        phrases[name] = [normalize(p) for p in combined]
    return phrases


def resolve_metric(question: str, registry: dict[str, Metric]) -> ResolutionResult:
    normalized_question = normalize(question)
    phrases_by_metric = _all_phrases(registry)

    best_by_metric: dict[str, int] = {}
    for name, phrases in phrases_by_metric.items():
        best = 0
        for phrase in phrases:
            if len(phrase) >= 3 and phrase in normalized_question:
                best = max(best, len(phrase))
        if best:
            best_by_metric[name] = best

    if not best_by_metric:
        # Fuzzy fallback: closest single phrase across the whole catalog,
        # matched against the full question -- catches near-miss spelling
        # and word-order variance without ever inventing a metric that has
        # no real lexical relationship to what was asked.
        flat: list[tuple[str, str]] = [
            (phrase, name) for name, phrases in phrases_by_metric.items() for phrase in phrases
        ]
        close = difflib.get_close_matches(
            normalized_question, [p for p, _ in flat], n=1, cutoff=MIN_FUZZY_SCORE
        )
        if not close:
            return ResolutionResult(status="unresolvable", unresolved_term=question.strip())
        matched_phrase = close[0]
        name = next(n for p, n in flat if p == matched_phrase)
        best_by_metric[name] = len(matched_phrase)

    ranked = sorted(best_by_metric.items(), key=lambda kv: kv[1], reverse=True)
    top_score = ranked[0][1]
    tied = [name for name, score in ranked if top_score - score <= AMBIGUITY_MARGIN]

    canonical_groups = {_canonical_target(name, registry) for name in tied}
    if len(canonical_groups) > 1:
        candidates = tuple(
            Candidate("metric", name, registry[name].display_name, score)
            for name, score in ranked
            if name in tied
        )
        return ResolutionResult(status="ambiguous", candidates=candidates)

    # All tied candidates are the same underlying metric (direct hit or
    # alias) -- resolved, not ambiguous. Prefer a non-alias name so the
    # citation points at the metric that actually owns the formula.
    chosen = next((n for n in tied if registry[n].type != "alias"), tied[0])
    metric = registry[chosen]
    if metric.status == "blocked":
        return ResolutionResult(
            status="unavailable", metric=chosen, blocked_reason=metric.blocked_reason
        )
    return ResolutionResult(status="resolved", metric=chosen)


def resolve_group_by_dims(question: str) -> list[str]:
    """Dimension specs (e.g. "geography.country_code") to add to
    QueryRequest.dimensions -- triggered by an explicit "by/per/por <attr>"
    phrase, since grouping (unlike filtering) has no value to detect on its
    own.
    """
    normalized_question = normalize(question)
    found: list[str] = []
    for attr in DIMENSION_ATTRIBUTES:
        for label in (*attr.en, *attr.es):
            norm_label = normalize(label)
            for trigger in _GROUP_BY_TRIGGERS:
                if f"{trigger}{norm_label}" in normalized_question:
                    if attr.spec not in found:
                        found.append(attr.spec)
                    break
    return found


def resolve_filters(question: str) -> dict[str, str]:
    """Filter values with a closed, catalog-curated vocabulary
    (docs/business/parameters.md's six countries, the three store formats,
    the six sales channels, the twelve product categories, private label) --
    detected directly by value, not by requiring the attribute noun to also
    be present ("margin in Mexico" names no attribute word at all).
    """
    normalized_question = normalize(question)
    filters: dict[str, str] = {}

    for phrase, code in COUNTRY_VALUES.items():
        if normalize(phrase) in normalized_question:
            filters["geography.country_code"] = code
            break

    for phrase, value in STORE_FORMAT_VALUES.items():
        if normalize(phrase) in normalized_question:
            filters["store.store_format"] = value
            break

    for phrase, value in CHANNEL_VALUES.items():
        if normalize(phrase) in normalized_question:
            filters["sales_channel.channel_name"] = value
            break

    for phrase, value in CATEGORY_VALUES.items():
        if normalize(phrase) in normalized_question:
            filters["product.category"] = value
            break

    for phrase in PRIVATE_LABEL_PHRASES:
        if normalize(phrase) in normalized_question:
            filters["product.is_private_label"] = True
            break

    return filters


def resolve_dimension_filters(question: str) -> tuple[list[str], dict[str, str]]:
    """Convenience wrapper combining group-by and filter resolution -- the
    single call `parser.rule_based` needs.
    """
    return resolve_group_by_dims(question), resolve_filters(question)


__all__ = [
    "AMBIGUITY_MARGIN",
    "Candidate",
    "DimAttr",
    "ResolutionResult",
    "normalize",
    "resolve_dimension_filters",
    "resolve_filters",
    "resolve_group_by_dims",
    "resolve_metric",
]
