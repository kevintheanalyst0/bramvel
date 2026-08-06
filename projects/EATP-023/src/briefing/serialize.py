"""One JSON shape for a briefing, shared by the live API (`app/main.py`) and
the pre-authored scenario library (`data/scenarios.json`, built by
`scripts/build_scenarios.py`) -- so the frontend renders both identically
and a demo-mode scenario is indistinguishable in shape from a live response.
"""

from __future__ import annotations

from .formatting import format_group_label, format_headline_change, format_value
from .generator import Briefing


def serialize_briefing(
    briefing: Briefing, narrative: dict, mode: str, from_scenario_library: bool
) -> dict:
    return {
        "role_code": briefing.role_code,
        "role_title": briefing.role_title,
        "remit": briefing.remit,
        "as_of_date": briefing.as_of_date,
        "week_start": briefing.week_start,
        "week_end": briefing.week_end,
        "prior_week_start": briefing.prior_week_start,
        "prior_week_end": briefing.prior_week_end,
        "mode": mode,
        "from_scenario_library": from_scenario_library,
        "headline": [
            {
                "metric": h.metric,
                "display_name": h.display_name,
                "format": h.format,
                "direction": h.direction,
                "cadence": h.cadence,
                "period_start": h.period_start,
                "period_end": h.period_end,
                "formula": h.formula,
                "current_value": h.current_value,
                "prior_value": h.prior_value,
                "delta": h.delta,
                "delta_pct": h.delta_pct,
                "current_display": format_value(h.current_value, h.format),
                "prior_display": format_value(h.prior_value, h.format),
                "change_display": format_headline_change(h.format, h.delta, h.delta_pct),
                "is_anomaly": h.anomaly.is_anomaly,
                "modified_z": h.anomaly.modified_z,
            }
            for h in briefing.headline
        ],
        "decomposition": (
            {
                "metric": briefing.decomposition.metric,
                "dimension_label": briefing.decomposition_label,
                "period_start": briefing.decomposition_period_start,
                "period_end": briefing.decomposition_period_end,
                "total_current": briefing.decomposition.total_current,
                "total_prior": briefing.decomposition.total_prior,
                "total_delta": briefing.decomposition.total_delta,
                "contributions": [
                    {
                        "group": format_group_label(c.group),
                        "current": c.current,
                        "prior": c.prior,
                        "delta": c.delta,
                        "share_of_total_delta": c.share_of_total_delta,
                    }
                    for c in briefing.decomposition.contributions
                ],
            }
            if briefing.decomposition is not None
            else None
        ),
        "top_movers": [
            {
                "metric": m.metric,
                "display_name": m.display_name,
                "kind": m.kind,
                "delta": m.delta,
                "delta_pct": m.delta_pct,
                "is_anomaly": m.is_anomaly,
            }
            for m in briefing.top_movers
        ],
        "narrative": narrative,
    }
