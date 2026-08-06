"""Value formatting shared by the deterministic narrative, the LLM-facing
fact sheet and the app's API response -- one place so a number is never
formatted two different ways in the same briefing.
"""

from __future__ import annotations


def format_value(value: float | None, fmt: str) -> str:
    if value is None:
        return "n/a"
    if fmt == "currency_eur":
        return f"€{value:,.0f}"
    if fmt == "percent":
        return f"{value * 100:.1f}%"
    if fmt == "ratio":
        return f"{value:.1f}x"
    if fmt == "count":
        return f"{value:,.0f}"
    if fmt == "days":
        return f"{value:.0f} days"
    return f"{value:,.2f}"


def format_delta_pct(delta_pct: float | None) -> str:
    if delta_pct is None:
        return "n/a"
    sign = "+" if delta_pct >= 0 else ""
    return f"{sign}{delta_pct * 100:.1f}%"


def format_headline_change(fmt: str, delta: float | None, delta_pct: float | None) -> str:
    """The change figure shown next to a headline metric.

    A metric whose own `format` is "percent" (Gross Margin %, Sales Growth
    %, ...) is itself a rate -- its week-over-week *relative* change
    (`delta_pct`) is a percent-of-a-percent, which turns nonsensical the
    moment the prior value is near zero or crosses sign (Like-for-Like
    Sales % moving from -14.0% to +1.8% is a genuine, simple +15.8-point
    recovery; `delta_pct` reports that as "-112.9%", a division artifact,
    not a business fact). Percentage-point movement is what a reader
    actually wants for a rate metric, so that is what is shown; every other
    format keeps the plain relative change.
    """
    if delta is None:
        return "n/a"
    if fmt == "percent":
        points = delta * 100
        sign = "+" if points >= 0 else ""
        return f"{sign}{points:.1f} pts"
    return format_delta_pct(delta_pct)


def format_delta(delta: float | None, fmt: str) -> str:
    if delta is None:
        return "n/a"
    sign = "+" if delta >= 0 else "-"
    return f"{sign}{format_value(abs(delta), fmt)}"


_GROUP_LABELS = {
    "corporate": "Corporate",
    "distribution_centre": "Distribution Centre",
    "regional_warehouse": "Regional Warehouse",
    "store_operations": "Store Operations",
    "hyper": "Hyper",
    "market": "Market",
    "express": "Express",
}


def format_group_label(group: str) -> str:
    """Dimension values as stored (department_group, store_format, ...) are
    lowercase/snake_case source codes, not display text -- map the known
    ones to a readable label and pass anything else (country codes,
    product categories) through unchanged.
    """
    return _GROUP_LABELS.get(group, group)
