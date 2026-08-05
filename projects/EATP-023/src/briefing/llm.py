"""Live-mode narrative: Claude Haiku rewrites the already-computed briefing
facts into business-language prose. Used only when `ANTHROPIC_API_KEY` is
set -- `docs/governance/stack.md`: "Demo mode ... is the default; live calls
only when ANTHROPIC_API_KEY is configured. Prefer Haiku."

The model never computes a number and never sees raw warehouse data -- it
receives exactly the formatted facts `narrative.py`'s deterministic path
already computed (`generator.Briefing`), with an explicit instruction to use
only those numbers. That instruction is not trusted on its own:
`validate_against_facts` re-extracts every numeric token the model's output
actually contains and rejects the response if any of them doesn't match a
number it was given (within a small rounding tolerance) -- the charter's
"Briefings contain only numbers sourced from the semantic layer" is enforced
in code here, not just asked of the model. Any rejection or API failure
falls back to `narrative.build_narrative`'s deterministic text, the same
`LiveParseError`-and-fallback shape EATP-022's `llm.py` uses.
"""

from __future__ import annotations

import os
import re
from datetime import date

import anthropic

from .formatting import format_headline_change, format_value
from .generator import Briefing, HeadlineResult
from .narrative import period_phrase

MODEL = "claude-haiku-4-5"

# A digit-lookbehind keeps a hyphenated date range ("Dec 22-28") from being
# misread as "22" and "-28" -- a '-' only starts a number when it is not
# itself glued to a preceding digit, which is also true of every genuine
# negative figure this project ever formats (always preceded by whitespace
# or the start of a sentence).
_NUMBER_RE = re.compile(r"(?<!\d)[-+]?\d[\d,]*\.?\d*")


class LiveNarrativeError(Exception):
    """Raised on any failure of the live narrative path; callers fall back
    to `narrative.build_narrative`.
    """


def _numeric_tokens(text: str) -> list[float]:
    tokens = []
    for raw in _NUMBER_RE.findall(text):
        try:
            tokens.append(float(raw.replace(",", "")))
        except ValueError:
            continue
    return tokens


def _fact_numbers(headline: HeadlineResult) -> list[float]:
    numbers = []
    for value in (headline.current_value, headline.prior_value, headline.delta):
        if value is not None:
            # Both the raw fraction and its *100 form are allowed: a
            # "percent"-format metric is itself a fraction (0.018 = 1.8%),
            # and its change is shown in points (delta * 100, e.g. "15.8
            # pts") -- see formatting.format_headline_change.
            numbers += [value, round(value, 1), round(value), value * 100, round(value * 100, 1)]
    if headline.delta_pct is not None:
        pct = headline.delta_pct * 100
        numbers += [pct, round(pct, 1), round(pct)]
    return numbers


def _allowed_numbers(briefing: Briefing) -> list[float]:
    numbers: list[float] = []
    for headline in briefing.headline:
        numbers += _fact_numbers(headline)
        period_date = date.fromisoformat(headline.period_start)
        numbers += [period_date.year, period_date.day]
        numbers += [date.fromisoformat(headline.period_end).day]
    if briefing.decomposition is not None:
        for contribution in briefing.decomposition.contributions:
            for value in (contribution.current, contribution.prior, contribution.delta):
                numbers += [value, round(value, 1), round(value)]
            if contribution.share_of_total_delta is not None:
                share = contribution.share_of_total_delta * 100
                numbers += [share, round(share, 1), round(share)]
        numbers += [
            briefing.decomposition.total_delta,
            round(briefing.decomposition.total_delta, 1),
            round(briefing.decomposition.total_delta),
        ]
    return numbers


def validate_against_facts(text: str, briefing: Briefing, tolerance: float = 0.05) -> bool:
    """True iff every numeric token in `text` matches one of the briefing's
    own computed numbers within a small rounding tolerance. Small numbers
    (percentages, ratios) get an absolute tolerance floor so "2.8%" isn't
    rejected for rounding to one decimal; large numbers (euro amounts) get a
    relative one.
    """
    allowed = _allowed_numbers(briefing)
    if not allowed:
        return False
    for token in _numeric_tokens(text):
        band = max(abs(token) * tolerance, 0.5)
        if not any(abs(token - a) <= band for a in allowed):
            return False
    return True


def _facts_block(briefing: Briefing) -> str:
    lines = [f"Role: {briefing.role_title} ({briefing.remit})"]
    for h in briefing.headline:
        lines.append(
            f"- {h.display_name} in {period_phrase(h)}: {format_value(h.current_value, h.format)} "
            f"(prior period {format_value(h.prior_value, h.format)}, "
            f"change {format_headline_change(h.format, h.delta, h.delta_pct)}"
            f"{', unusual vs. its trailing history' if h.anomaly.is_anomaly else ''})"
        )
    if briefing.decomposition is not None and briefing.decomposition.contributions:
        lines.append(f"Breakdown by {briefing.decomposition_label} (top contributors to the move):")
        for c in briefing.decomposition.contributions[:3]:
            share = (
                f"{c.share_of_total_delta * 100:.0f}%"
                if c.share_of_total_delta is not None
                else "n/a"
            )
            lines.append(f"  - {c.group}: {c.delta:+,.0f} ({share} of the total move)")
    return "\n".join(lines)


_SYSTEM_PROMPT = (
    "You write a one-paragraph executive briefing lead from a fixed set of already-computed "
    "business facts. Rules, absolute: (1) Use only the numbers given below -- never compute, "
    "round differently, estimate or invent one. (2) Direct tone: state what changed first, no "
    "greeting, no sign-off, no 'I hope this helps'. (3) 3-5 sentences, plain business English. "
    "(4) Lead with the single most important movement, mention at most two more, and end with the "
    "breakdown if one is given. (5) Never recommend an action -- describe what changed and where, "
    "nothing more."
)


def build_live_narrative(briefing: Briefing) -> str:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise LiveNarrativeError("ANTHROPIC_API_KEY not configured")

    client = anthropic.Anthropic()
    try:
        response = client.messages.create(
            model=MODEL,
            max_tokens=400,
            system=_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": _facts_block(briefing)}],
        )
    except anthropic.APIError as e:
        raise LiveNarrativeError(f"Anthropic API call failed: {e}") from e

    text_blocks = [b.text for b in response.content if b.type == "text"]
    text = "\n".join(text_blocks).strip()
    if not text:
        raise LiveNarrativeError("Model returned no text")
    if not validate_against_facts(text, briefing):
        raise LiveNarrativeError("Model output contains a number not present in the source facts")
    return text
