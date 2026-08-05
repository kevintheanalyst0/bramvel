"""Orchestrates one executive's briefing: headline KPIs (current vs. prior
period), anomaly detection over trailing history, variance decomposition of
the role's primary metric, and prioritisation of what merits attention.

Two cadences, per metric (`roles.py`'s `MetricSpec.cadence`):

  weekly   The default. `fact_inventory_snapshot` lands on the Sunday of
           every ISO week (verified against the built `dev` warehouse), so
           a Monday-Sunday window is exactly one snapshot -- the same grain
           EATP-009/014 already report inventory at. Daily would be too
           noisy for a "what changed" briefing; monthly collides with
           `docs/domains/finance.md`'s "close takes six working days" (the
           current month is always incomplete before D+6).
  monthly  `operating_expenses`, `ebitda`, `ebitda_margin_pct` and
           `days_payable_outstanding` only. `fact_gl_entry` posts OPEX
           exactly once per calendar month, on the last day (verified: 12
           distinct OPEX dates in 2025, one per month) -- a weekly window
           would show these as zero/undefined every week but one. Found
           while building this project; two related correctness bugs this
           surfaced in the shared computed-metric code (a crash on a
           no-OPEX period, and a missing COGS annualisation) were fixed in
           `bramvel_platform/semantic/engine/computed.py`, their own commit.

Every number returned here is a direct
`bramvel_platform.semantic.engine.resolver.resolve()` call -- nothing here
recomputes a formula.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

import duckdb

from bramvel_platform.lib.dates import iso_week_end, iso_week_start
from bramvel_platform.semantic.engine.builder import QueryRequest
from bramvel_platform.semantic.engine.registry import Metric, load_registry
from bramvel_platform.semantic.engine.resolver import resolve

from ..anomaly.detector import AnomalyResult, detect
from ..explain.decompose import VarianceDecomposition, decompose
from .roles import RoleDef, decomposition_cadence, get_role

REPO_ROOT = Path(__file__).resolve().parents[4]
KPI_CATALOG_PATH = REPO_ROOT / "docs" / "catalogs" / "kpi-catalog.md"
_TABLE_ROW = re.compile(r"^\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|$")

TRAILING_PERIODS = 12  # 12 weeks, or 12 months -- whichever the metric's own cadence is
Period = tuple[str, str]


@lru_cache(maxsize=1)
def load_formula_text() -> dict[str, str]:
    """display_name -> Formula, parsed straight from kpi-catalog.md's own
    tables -- same technique as EATP-022/024's `resolver/catalog.py`, so a
    citation always quotes the real catalog row, never a hand-copied
    paraphrase that could drift.
    """
    formulas: dict[str, str] = {}
    for line in KPI_CATALOG_PATH.read_text().splitlines():
        m = _TABLE_ROW.match(line)
        if not m:
            continue
        metric, formula, _grain, _notes = m.groups()
        if "`" not in formula or metric in ("Metric", "---", "Term"):
            continue
        formulas[metric] = formula.replace("`", "").strip()
    return formulas


# --- Period arithmetic -------------------------------------------------------


def last_complete_iso_week(as_of: date) -> tuple[date, date]:
    """The most recent Monday-Sunday ISO week that has fully elapsed by
    `as_of`. If `as_of` itself falls mid-week, that week is incomplete and
    the prior one is used instead.
    """
    week_end = iso_week_end(as_of)
    if week_end > as_of:
        week_end -= timedelta(days=7)
    return iso_week_start(week_end), week_end


def _month_end(month_start: date) -> date:
    last_day = calendar.monthrange(month_start.year, month_start.month)[1]
    return date(month_start.year, month_start.month, last_day)


def _step_back_month(month_start: date) -> date:
    if month_start.month == 1:
        return date(month_start.year - 1, 12, 1)
    return date(month_start.year, month_start.month - 1, 1)


def last_complete_month(as_of: date) -> tuple[date, date]:
    """The most recent calendar month that has fully elapsed by `as_of`
    (inclusive: `as_of` on the month's own last day counts as complete).
    """
    month_start = as_of.replace(day=1)
    if as_of != _month_end(month_start):
        month_start = _step_back_month(month_start)
    return month_start, _month_end(month_start)


def _current_period(cadence: str, as_of: date) -> tuple[date, date]:
    return last_complete_month(as_of) if cadence == "monthly" else last_complete_iso_week(as_of)


def _prior_period(cadence: str, current_start: date, current_end: date) -> tuple[date, date]:
    if cadence == "monthly":
        prior_start = _step_back_month(current_start)
        return prior_start, _month_end(prior_start)
    return current_start - timedelta(days=7), current_end - timedelta(days=7)


def _trailing_periods(cadence: str, current_start: date, current_end: date, n: int) -> list[Period]:
    """`n` periods ending at (`current_start`, `current_end`), oldest first."""
    if cadence == "monthly":
        starts = [current_start]
        for _ in range(n - 1):
            starts.append(_step_back_month(starts[-1]))
        starts.reverse()
        return [(str(s), str(_month_end(s))) for s in starts]

    return [
        (str(current_start - timedelta(days=7 * i)), str(current_end - timedelta(days=7 * i)))
        for i in range(n - 1, -1, -1)
    ]


def metric_series(
    con: duckdb.DuckDBPyConnection,
    metric_name: str,
    registry: dict[str, Metric],
    cadence: str,
    current_start: date,
    current_end: date,
    n_periods: int,
) -> list[float | None]:
    """`n_periods` company-wide values for the periods ending at
    (`current_start`, `current_end`), oldest first. `None` for a period a
    `computed`-type metric can't resolve rather than raising --
    `detector.detect` treats `None` as missing, not zero.
    """
    values: list[float | None] = []
    for start, end in _trailing_periods(cadence, current_start, current_end, n_periods):
        request = QueryRequest(metric=metric_name, period_start=start, period_end=end)
        try:
            rows = resolve(con, request, registry)
            values.append(rows[0][metric_name] if rows else None)
        except Exception:
            values.append(None)
    return values


# --- Headline KPIs ------------------------------------------------------------


@dataclass(frozen=True)
class HeadlineResult:
    metric: str
    display_name: str
    format: str
    direction: str
    cadence: str
    period_start: str
    period_end: str
    formula: str | None
    current_value: float | None
    prior_value: float | None
    delta: float | None
    delta_pct: float | None  # None when prior_value is 0/None (undefined growth)
    anomaly: AnomalyResult


_EMPTY_ANOMALY = AnomalyResult(
    current_value=0.0, baseline_median=None, modified_z=None, is_anomaly=False, history_weeks=0
)


def _headline_result(
    con: duckdb.DuckDBPyConnection,
    registry: dict[str, Metric],
    metric_name: str,
    fmt: str,
    direction: str,
    cadence: str,
    as_of: date,
) -> HeadlineResult:
    formulas = load_formula_text()
    metric = registry[metric_name]
    current_start, current_end = _current_period(cadence, as_of)

    series = metric_series(
        con, metric_name, registry, cadence, current_start, current_end, TRAILING_PERIODS + 1
    )
    *history, current = series
    prior = history[-1] if history else None

    anomaly = detect(history, current) if current is not None else _EMPTY_ANOMALY
    delta = (current - prior) if (current is not None and prior is not None) else None
    delta_pct = (delta / prior) if (delta is not None and prior) else None

    return HeadlineResult(
        metric=metric_name,
        display_name=metric.display_name,
        format=fmt,
        direction=direction,
        cadence=cadence,
        period_start=str(current_start),
        period_end=str(current_end),
        formula=formulas.get(metric.display_name),
        current_value=current,
        prior_value=prior,
        delta=delta,
        delta_pct=delta_pct,
        anomaly=anomaly,
    )


# --- Prioritisation ------------------------------------------------------------


@dataclass(frozen=True)
class MoverItem:
    metric: str
    display_name: str
    kind: str  # "risk" | "opportunity" | "watch"
    delta: float | None
    delta_pct: float | None
    is_anomaly: bool
    priority_score: float


PERCENTAGE_POINT_PRIORITY_SCALE = (
    10  # a 1.0pp move on a rate metric ~ a 10% relative move elsewhere
)


def _priority_score(headline: HeadlineResult) -> float:
    """`delta_pct` -- the *relative* change -- is meaningless for a metric
    whose own format is already "percent": dividing by a prior value near
    zero (or of the opposite sign, e.g. Like-for-Like Sales % moving from
    -14.0% to +1.8%) produces an artifact like "-112.9%" with no business
    meaning, which would otherwise dominate every other metric's score. For
    those metrics the percentage-point move itself (already a bounded,
    comparable quantity) is used instead, scaled up so a multi-point swing
    ranks comparably to a double-digit relative move on a currency/count
    metric -- the same reasoning `formatting.format_headline_change` uses to
    choose what to display.
    """
    if headline.delta is None:
        return 0.0
    if headline.format == "percent":
        magnitude = abs(headline.delta) * PERCENTAGE_POINT_PRIORITY_SCALE
    else:
        magnitude = abs(headline.delta_pct) if headline.delta_pct is not None else 0.0
    # A flat bonus, not a multiplier: an anomaly is unusual *relative to its
    # own trailing history*, which can have very low variance (Operating
    # Expenses stepping from one tight monthly plateau to another shows a
    # ~0% week-over-week move yet is still a genuine step change worth
    # surfacing) -- multiplying a near-zero magnitude by 2 would still rank
    # it last.
    anomaly_bonus = 0.2 if headline.anomaly.is_anomaly else 0.0
    return magnitude + anomaly_bonus


def _classify(headline: HeadlineResult) -> str:
    if headline.delta is None or headline.delta == 0 or headline.direction == "neutral":
        return "watch"
    is_up = headline.delta > 0
    good = (headline.direction == "higher_is_better" and is_up) or (
        headline.direction == "lower_is_better" and not is_up
    )
    return "opportunity" if good else "risk"


def _top_movers(headline: tuple[HeadlineResult, ...], limit: int = 5) -> tuple[MoverItem, ...]:
    scored = [
        MoverItem(
            metric=h.metric,
            display_name=h.display_name,
            kind=_classify(h),
            delta=h.delta,
            delta_pct=h.delta_pct,
            is_anomaly=h.anomaly.is_anomaly,
            priority_score=_priority_score(h),
        )
        for h in headline
    ]
    scored.sort(key=lambda m: m.priority_score, reverse=True)
    return tuple(scored[:limit])


# --- Briefing assembly ---------------------------------------------------------


@dataclass(frozen=True)
class Briefing:
    role_code: str
    role_title: str
    remit: str
    as_of_date: str
    week_start: str
    week_end: str
    prior_week_start: str
    prior_week_end: str
    headline: tuple[HeadlineResult, ...]
    decomposition: VarianceDecomposition | None
    decomposition_label: str
    decomposition_period_start: str | None
    decomposition_period_end: str | None
    top_movers: tuple[MoverItem, ...]


def generate_briefing(
    con: duckdb.DuckDBPyConnection,
    role_code: str,
    as_of_date: date,
    registry: dict[str, Metric] | None = None,
) -> Briefing:
    role: RoleDef = get_role(role_code)
    registry = registry or load_registry()

    week_start, week_end = last_complete_iso_week(as_of_date)
    prior_week_start, prior_week_end = _prior_period("weekly", week_start, week_end)

    headline = tuple(
        _headline_result(
            con, registry, spec.name, spec.format, spec.direction, spec.cadence, as_of_date
        )
        for spec in role.headline
    )

    decomposition: VarianceDecomposition | None = None
    decomp_start = decomp_end = None
    if role.decomposition_metric in registry:
        cadence = decomposition_cadence(role)
        current_start, current_end = _current_period(cadence, as_of_date)
        prior_start, prior_end = _prior_period(cadence, current_start, current_end)
        decomposition = decompose(
            con,
            role.decomposition_metric,
            role.decomposition_dimension,
            (str(current_start), str(current_end)),
            (str(prior_start), str(prior_end)),
            registry,
        )
        decomp_start, decomp_end = str(current_start), str(current_end)

    return Briefing(
        role_code=role.code,
        role_title=role.title,
        remit=role.remit,
        as_of_date=str(as_of_date),
        week_start=str(week_start),
        week_end=str(week_end),
        prior_week_start=str(prior_week_start),
        prior_week_end=str(prior_week_end),
        headline=headline,
        decomposition=decomposition,
        decomposition_label=role.decomposition_label,
        decomposition_period_start=decomp_start,
        decomposition_period_end=decomp_end,
        top_movers=_top_movers(headline),
    )
