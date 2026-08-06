"""Deterministic, template-built prose -- the demo-mode narrative, always
available with no `ANTHROPIC_API_KEY` and the fallback whenever the live
path (`llm.py`) fails or fails validation.

Tone: direct, headline-first, no greeting (Kevin's preference, checked
during Phase 2 design) -- the first sentence states what changed, nothing
about the assistant or the reader precedes it. Every sentence here is built
from `Briefing`'s own already-computed fields; nothing is invented or
recomputed.
"""

from __future__ import annotations

from datetime import date

from ..explain.decompose import DimensionContribution
from .formatting import format_delta, format_group_label, format_headline_change, format_value
from .generator import Briefing, HeadlineResult, MoverItem


def _short_date(iso_date: str) -> str:
    return date.fromisoformat(iso_date).strftime("%b %d")


def period_phrase(headline: HeadlineResult) -> str:
    if headline.cadence == "monthly":
        return date.fromisoformat(headline.period_start).strftime("%B %Y")
    return f"the week of {_short_date(headline.period_start)}-{_short_date(headline.period_end)}"


def _mover_sentence(mover: MoverItem, headline: HeadlineResult) -> str:
    verb = "rose" if (mover.delta or 0) >= 0 else "fell"
    change = format_headline_change(headline.format, mover.delta, mover.delta_pct)
    sentence = (
        f"{headline.display_name} {verb} {change} to "
        f"{format_value(headline.current_value, headline.format)} in {period_phrase(headline)}."
    )
    if mover.is_anomaly:
        sentence += " That is outside its normal range for the trailing period."
    return sentence


def _decomposition_sentence(briefing: Briefing) -> str | None:
    decomposition = briefing.decomposition
    if decomposition is None or not decomposition.contributions or not decomposition.total_delta:
        return None
    headline_by_metric = {h.metric: h for h in briefing.headline}
    fmt = (
        headline_by_metric[decomposition.metric].format
        if decomposition.metric in headline_by_metric
        else "count"
    )
    top: DimensionContribution = decomposition.contributions[0]
    verb = "gained" if top.delta >= 0 else "lost"
    share = (
        f"{abs(top.share_of_total_delta) * 100:.0f}% of"
        if top.share_of_total_delta is not None
        else "most of"
    )
    return (
        f"By {briefing.decomposition_label}, {format_group_label(top.group)} {verb} "
        f"{format_value(abs(top.delta), fmt)} -- {share} the total "
        f"{format_delta(decomposition.total_delta, fmt)} move."
    )


def build_narrative(briefing: Briefing) -> dict:
    """{"lead": str, "bullets": [str, ...], "decomposition_note": str | None}"""
    headline_by_metric = {h.metric: h for h in briefing.headline}
    movers = [m for m in briefing.top_movers if m.delta is not None]
    if not movers:
        return {
            "lead": f"No week-over-week movement to report for {briefing.role_title} this period.",
            "bullets": [],
            "decomposition_note": None,
        }

    lead = _mover_sentence(movers[0], headline_by_metric[movers[0].metric])
    bullets = [_mover_sentence(m, headline_by_metric[m.metric]) for m in movers[1:4]]
    return {
        "lead": lead,
        "bullets": bullets,
        "decomposition_note": _decomposition_sentence(briefing),
    }
