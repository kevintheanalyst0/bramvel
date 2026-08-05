"""The five executive roles this assistant briefs, and what each one cares
about.

Reuses EATP-014 Executive Dashboard Platform's own role split (CEO, CFO,
CCO, COO, CSCO) and per-role headline metric sets
(`projects/EATP-014/docs/metric-map.md`) rather than inventing a new one --
same committee, same remit, so a CFO reading this briefing recognises the
same numbers they see on the dashboard. Narrowed to metrics whose registry
`type` is directly `resolve()`-able at a one-week grain (EBITDA, EBITDA
Margin % and Days Payable Outstanding ignore `dimensions` by design --
`bramvel_platform/semantic/engine/computed.py` -- so none of the five
decomposition targets below use them; they still appear as headline KPI
cards, just without a decomposition breakdown).

`direction` states which way is good news for that metric, purely to sort
"what merits attention" into risks vs. opportunities
(`briefing/generator.py`). It is a simplification -- e.g. Inventory
Turnover too high can itself signal stockout risk -- documented once here
rather than re-litigated per metric; a headline flag needs *a* default
direction to be useful at all.

`cadence` states the period length each metric is actually evaluated over.
Almost everything is "weekly" (ISO Monday-Sunday, matching
`fact_inventory_snapshot`'s own weekly posting -- see `generator.py`'s
module docstring). Three metrics are "monthly" instead: `fact_gl_entry`
posts OPEX exactly once per calendar month, on the last day (verified
against the built `dev` warehouse -- 12 distinct OPEX dates in 2025, one per
month), so `operating_expenses`, `ebitda` and `ebitda_margin_pct` are
structurally near-zero/undefined for any week that doesn't happen to land on
month-end. A weekly "briefing" showing those three as a real weekly delta
would misrepresent a posting-cadence artifact as a business move -- found
while building this project (see README "Design decisions"; two further
correctness bugs this surfaced in the shared computed-metric code were fixed
in `bramvel_platform/semantic/engine/computed.py`, their own commit).
`days_payable_outstanding` is also kept monthly here, for narrative
consistency with the rest of the CFO page, even though its own crash risk
(annualisation) was fixed independently of cadence.
"""

from __future__ import annotations

from dataclasses import dataclass

Format = str  # "currency_eur" | "percent" | "ratio" | "count" | "days"
Direction = str  # "higher_is_better" | "lower_is_better" | "neutral"
Cadence = str  # "weekly" | "monthly"


@dataclass(frozen=True)
class MetricSpec:
    name: str  # semantic registry metric name
    format: Format
    direction: Direction
    cadence: Cadence = "weekly"


@dataclass(frozen=True)
class RoleDef:
    code: str
    title: str
    remit: str
    headline: tuple[MetricSpec, ...]
    decomposition_metric: str
    decomposition_dimension: str
    decomposition_label: str


ROLES: dict[str, RoleDef] = {
    "ceo": RoleDef(
        code="CEO",
        title="Chief Executive Officer",
        remit="Company-wide performance across growth, profitability and stock discipline.",
        headline=(
            MetricSpec("net_sales", "currency_eur", "higher_is_better"),
            MetricSpec("sales_growth_pct", "percent", "higher_is_better"),
            MetricSpec("gross_margin_pct", "percent", "higher_is_better"),
            MetricSpec("ebitda_margin_pct", "percent", "higher_is_better", cadence="monthly"),
            MetricSpec("inventory_turnover", "ratio", "higher_is_better"),
        ),
        decomposition_metric="net_sales",
        decomposition_dimension="store.country_code",
        decomposition_label="country",
    ),
    "cfo": RoleDef(
        code="CFO",
        title="Chief Financial Officer",
        remit="Revenue, cost discipline and cash conversion.",
        headline=(
            MetricSpec("revenue", "currency_eur", "higher_is_better"),
            MetricSpec("ebitda", "currency_eur", "higher_is_better", cadence="monthly"),
            MetricSpec("ebitda_margin_pct", "percent", "higher_is_better", cadence="monthly"),
            MetricSpec("operating_expenses", "currency_eur", "lower_is_better", cadence="monthly"),
            MetricSpec("days_payable_outstanding", "days", "neutral", cadence="monthly"),
        ),
        decomposition_metric="operating_expenses",
        decomposition_dimension="department.department_group",
        decomposition_label="business unit",
    ),
    "cco": RoleDef(
        code="CCO",
        title="Chief Commercial Officer",
        remit="Customer-facing sales performance: revenue, basket and promotional cost.",
        headline=(
            MetricSpec("net_sales", "currency_eur", "higher_is_better"),
            MetricSpec("average_ticket", "currency_eur", "higher_is_better"),
            MetricSpec("units_sold", "count", "higher_is_better"),
            MetricSpec("like_for_like_sales_pct", "percent", "higher_is_better"),
            MetricSpec("discount_rate_pct", "percent", "lower_is_better"),
        ),
        decomposition_metric="net_sales",
        decomposition_dimension="product.category",
        decomposition_label="category",
    ),
    "coo": RoleDef(
        code="COO",
        title="Chief Operating Officer",
        remit="Store and channel operating efficiency: margin, cost and throughput.",
        headline=(
            MetricSpec("gross_margin_pct", "percent", "higher_is_better"),
            MetricSpec("ebitda_margin_pct", "percent", "higher_is_better", cadence="monthly"),
            MetricSpec("operating_expenses", "currency_eur", "lower_is_better", cadence="monthly"),
            MetricSpec("sell_through_pct", "percent", "higher_is_better"),
            MetricSpec("units_sold", "count", "higher_is_better"),
        ),
        decomposition_metric="units_sold",
        decomposition_dimension="store.store_format",
        decomposition_label="store format",
    ),
    "csco": RoleDef(
        code="CSCO",
        title="Chief Supply Chain Officer",
        remit="Stock availability and inventory health across the network.",
        headline=(
            MetricSpec("inventory_turnover", "ratio", "higher_is_better"),
            MetricSpec("days_of_inventory", "days", "lower_is_better"),
            MetricSpec("stockout_rate_pct", "percent", "lower_is_better"),
            MetricSpec("in_stock_rate_pct", "percent", "higher_is_better"),
            MetricSpec("inventory_value", "currency_eur", "neutral"),
        ),
        decomposition_metric="inventory_value",
        decomposition_dimension="product.category",
        decomposition_label="category",
    ),
}


def get_role(code: str) -> RoleDef:
    role = ROLES.get(code.lower())
    if role is None:
        raise KeyError(f"Unknown executive role {code!r}. Expected one of {sorted(ROLES)}.")
    return role


def decomposition_cadence(role: RoleDef) -> Cadence:
    """The decomposition target is always one of the role's own headline
    metrics (by construction, see each RoleDef above) -- its cadence comes
    from that entry rather than being repeated as a separate field that
    could drift out of sync with it.
    """
    for spec in role.headline:
        if spec.name == role.decomposition_metric:
            return spec.cadence
    raise KeyError(
        f"{role.code}'s decomposition_metric {role.decomposition_metric!r} is not "
        "one of its own headline metrics."
    )
