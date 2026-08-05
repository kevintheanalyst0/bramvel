"""Volume -> labour hours, via an explicitly stated productivity rate per
series.

**Why these rates are stated assumptions, not derived from
`fact_employee_snapshot`.** `bramvel_platform/semantic/registry/hr.yaml`
already marks `full_time_equivalent` `status: blocked`: the table has no
`fte_ratio` column, only `employment_type` (full_time / part_time /
seasonal), and "converting employment_type to an FTE ratio (e.g. part_time
= 0.5) would mean inventing a business figure not present in
docs/business/parameters.md." Backing this project's productivity rate out
of headcount would hit exactly the same wall one step later (headcount
divided by an invented hours-per-employee-type figure). The charter's own
acceptance criterion asks for the opposite: "Labour translation states its
productivity assumptions explicitly" -- so the rates below are declared
outright, sourced from general retail/logistics/contact-centre staffing
benchmarks (not from this warehouse's data, and not claimed to be), the
same treatment `sales_transaction.py`'s docstring gives its own
undocumented rates (discount magnitude, promotional-line share): stated
plainly, not backed by a `docs/business/parameters.md` figure.

`volume / rate = required labour hours` -- the whole translation.
"""

from __future__ import annotations

# series_type -> { series_attr (or None) -> units handled per labour-hour }.
# store_txn is keyed by store_format (checkout throughput differs by
# format); warehouse_throughput by warehouse_type (a DC handles larger,
# more heavily-consolidated loads per shipment than a regional warehouse);
# service_case has one rate (a contact-centre agent, regardless of country).
PRODUCTIVITY_PER_LABOUR_HOUR: dict[str, dict[str | None, float]] = {
    "store_txn": {
        "hyper": 25.0,  # more lanes/self-checkout per staffed hour
        "market": 20.0,
        "express": 30.0,  # smaller baskets, faster throughput per transaction
    },
    "warehouse_throughput": {
        "distribution_centre": 4.0,  # larger, more heavily consolidated shipments
        "regional_warehouse": 6.0,
    },
    "service_case": {
        None: 2.5,  # cases per agent-hour, talk + wrap time included
    },
}


def productivity_rate(series_type: str, series_attr: str | None) -> float:
    rates = PRODUCTIVITY_PER_LABOUR_HOUR.get(series_type)
    if rates is None:
        raise ValueError(f"Unknown series_type {series_type!r}.")
    if series_attr in rates:
        return rates[series_attr]
    # service_case has no series_attr; any other unmapped attr is a bug in
    # the caller, not a silent fallback -- fail loudly rather than guess.
    raise ValueError(
        f"No productivity rate for series_type={series_type!r}, series_attr={series_attr!r}."
    )


def labour_hours_required(volume: float, series_type: str, series_attr: str | None) -> float:
    """Forecast volume for one series-day -> labour hours needed to handle it."""
    return volume / productivity_rate(series_type, series_attr)
