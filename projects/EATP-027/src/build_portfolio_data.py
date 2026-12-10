"""Builds portfolio.json -- the single static registry every page of the
portal reads (master dashboard, the 4 group dashboards, and the port map
the launcher/frontend use to link out to each project's own interface) --
and that every OTHER project's own sidebar also reads to know its group
siblings (see platform/design/static/sidebar.js).

Deliberately static rather than queried live: this project's charter (see
"Notes") keeps the door open for a future static export of the portal onto
a static host (Kevin's Netlify-hosted portfolio) without committing to
building that export now -- a static, versioned JSON is exactly what such a
host would serve as-is, and it means this build step, not a live warehouse
query, is the single place project metadata is assembled. Same "pre-
authored, written during development" precedent as the AI projects' own
scenario libraries (ADR-016).

Output lives under platform/design/static/ -- not projects/EATP-027/data/ --
because that directory is the one physical location every project's own
FastAPI app already mounts at /design (docs/governance/design-system.md:
"No project defines its own colors, fonts, or chart styling", same rule
applied to shared data now). One file on disk, read by 24 different
servers on 24 different ports; nothing to keep in sync by hand.

Every field here is read straight from roadmap/ROADMAP.md and each
project's own charter -- never invented (hard rule 5).

    uv run python projects/EATP-027/src/build_portfolio_data.py
"""

from __future__ import annotations

import csv
import json
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = PROJECT_DIR.parents[1]
sys.path.insert(0, str(REPO_ROOT))

from bramvel_platform.lib import parameters  # noqa: E402
from bramvel_platform.lib.db import get_duckdb_connection  # noqa: E402
from bramvel_platform.semantic.engine.builder import QueryRequest  # noqa: E402
from bramvel_platform.semantic.engine.registry import load_registry  # noqa: E402
from bramvel_platform.semantic.engine.resolver import resolve  # noqa: E402

ROADMAP_PATH = REPO_ROOT / "roadmap" / "ROADMAP.md"
CHARTERS_DIR = REPO_ROOT / "roadmap" / "charters"
OUTPUT_PATH = REPO_ROOT / "platform" / "design" / "static" / "portfolio.json"

# Category order fixed by Kevin's own grouping (matches roadmap/ROADMAP.md's
# "Execution order" waves) -- this drives the master dashboard's section
# order and each category's slug for the group dashboard URLs.
CATEGORY_ORDER = (
    "Enterprise Data Platform",
    "Business Intelligence",
    "Advanced Analytics",
    "Artificial Intelligence",
)

# Projects with no interactive app (foundational data-layer projects --
# their "deliverable" is the warehouse/semantic layer/MDM pipeline itself,
# consumed by everything else, not a browsable UI). Confirmed by absence of
# an app/ directory, not guessed.
NO_APP_PROJECTS = {"EATP-001", "EATP-002", "EATP-005"}

# The portal's own port -- special-cased rather than following the EATP-0XX
# -> 800XX convention every other project uses, since this is the one
# memorable "front door" address (matches uvicorn's own default port).
PORTAL_ID = "EATP-027"
PORTAL_PORT = 8000

_ROADMAP_ROW_RE = re.compile(
    r"^\|\s*(EATP-\d+)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|$"
)


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def parse_roadmap_projects() -> list[dict]:
    """Rows of the main `## Projects` table -- 5 columns (ID, Name,
    Category, Status, Depends on). Other tables in the file (Prerequisite,
    Recommended build order) have a different column count or don't start
    each row with the ID, so this regex naturally skips them."""
    rows = []
    for line in ROADMAP_PATH.read_text().splitlines():
        m = _ROADMAP_ROW_RE.match(line)
        if not m:
            continue
        project_id, name, category, status, depends_on = m.groups()
        if category not in CATEGORY_ORDER:
            continue  # guards against an incidental 5-column match elsewhere
        rows.append(
            {
                "id": project_id,
                "name": name,
                "category": category,
                "status": status,
                "depends_on": depends_on,
            }
        )
    return rows


def parse_objective(project_id: str) -> str:
    charter_path = CHARTERS_DIR / f"{project_id}.md"
    text = charter_path.read_text()
    match = re.search(r"## Objective\s*\n\n(.+?)\n\n##", text, re.DOTALL)
    if not match:
        raise ValueError(f"{charter_path} has no parseable ## Objective section")
    return " ".join(match.group(1).split())


def port_for(project_id: str) -> int | None:
    if project_id in NO_APP_PROJECTS:
        return None
    if project_id == PORTAL_ID:
        return PORTAL_PORT
    return 8000 + int(project_id.split("-")[1])


def category_slug(category: str) -> str:
    return category.lower().replace(" ", "-")


# ---------------------------------------------------------------------------
# Group cockpit data -- every number below is read the same way each
# project's own FastAPI app reads it: bramvel_platform.semantic.engine.
# resolver.resolve() against the read-only warehouse connection, or (for the
# three Enterprise Data Platform catalog/scorecard apps, which have no
# semantic-layer dependency at all) the project's own committed outputs/
# snapshot JSON. Nothing here is a new metric -- each is the exact metric
# already defined in docs/catalogs/kpi-catalog.md and already the primary
# card on that project's own Summary page (hard rules 5/6).
#
# History is 2021-01-01..2025-12-31 (docs/business/parameters.md); FY2025 is
# both the latest full year and every project's own "current" framing.
# ---------------------------------------------------------------------------
HISTORY_YEARS = (2021, 2022, 2023, 2024, 2025)
CURRENT_FY = 2025


def _fmt_eur_m(v: float | None) -> str:
    return "—" if v is None else f"€{v / 1e6:.1f}M"


def _fmt_int(v: float | None) -> str:
    return "—" if v is None else f"{round(v):,}"


def _fmt_pct(v: float | None) -> str:
    return "—" if v is None else f"{v * 100:.1f}%"


class _Semantic:
    """Thin wrapper around resolve() -- same call shape every project's own
    main.py already uses (a fresh cursor per call: DuckDBPyConnection is not
    thread-safe to share, and cursor() is the established fix, see
    EATP-008/app/main.py)."""

    def __init__(self) -> None:
        self.con = get_duckdb_connection(read_only=True)
        self.registry = load_registry()

    def close(self) -> None:
        self.con.close()

    def resolve(
        self,
        metric: str,
        dimensions: list[str] | None = None,
        filters: dict | None = None,
        period_start: str | None = None,
        period_end: str | None = None,
    ) -> list[dict]:
        request = QueryRequest(
            metric=metric,
            dimensions=dimensions or [],
            filters=filters or {},
            period_start=period_start,
            period_end=period_end,
        )
        return resolve(self.con.cursor(), request, self.registry)

    def scalar(self, metric: str, **kwargs) -> float | None:
        rows = self.resolve(metric, **kwargs)
        return rows[0][metric] if rows else None


# Per-project primary KPI: the exact metric and period each project's own
# Summary page already resolves for its first/headline card (verified against
# each project's app/main.py and app/static/index.html). "kind" controls how
# a given year's period bounds are built when computing this same metric a
# year earlier, for the YoY comparison every card below uses:
#   flow            -- full calendar year, e.g. Net Sales
#   snapshot_month  -- December snapshot, e.g. On-Hand Units
#   snapshot_point  -- period_end only, e.g. Active Customers, Headcount
BI_PROJECT_KPIS = {
    "EATP-008": {
        "metric": "net_sales",
        "label": "Net Sales",
        "kind": "flow",
        "fmt": _fmt_eur_m,
        "trend_metric": "sales_growth_pct",
    },
    "EATP-009": {
        "metric": "on_hand_units",
        "label": "On-Hand Units",
        "kind": "snapshot_month",
        "fmt": _fmt_int,
    },
    "EATP-010": {
        "metric": "purchase_spend",
        "label": "Purchase Spend",
        "kind": "flow",
        "fmt": _fmt_eur_m,
    },
    "EATP-011": {
        "metric": "revenue",
        "label": "Revenue",
        "kind": "flow",
        "fmt": _fmt_eur_m,
        "trend_metric": "sales_growth_pct",
    },
    "EATP-012": {
        "metric": "active_customers",
        "label": "Active Customers",
        "kind": "snapshot_point",
        "fmt": _fmt_int,
    },
    "EATP-013": {
        "metric": "headcount",
        "label": "Headcount",
        "kind": "snapshot_point",
        "fmt": _fmt_int,
    },
    "EATP-014": {
        "metric": "net_sales",
        "label": "Net Sales",
        "kind": "flow",
        "fmt": _fmt_eur_m,
        "trend_metric": "sales_growth_pct",
    },
    "EATP-015": {"metric": "shipments", "label": "Shipments", "kind": "flow", "fmt": _fmt_int},
}

# The 4 domains shown as the group's own quick-glance KPI row -- Sales,
# Inventory, Financial and Customer, the four pillars a retailer's executive
# reads first. Procurement, HR, Executive Dashboard and Operational
# Performance stay in the quick-access list but don't duplicate the row.
BI_HEADLINE_PROJECTS = ("EATP-008", "EATP-009", "EATP-011", "EATP-012")


def _wrap_label(name: str, max_line_len: int = 14) -> str:
    """Greedy word-wrap with a real '\\n' -- ECharts radar axisName doesn't
    reliably auto-wrap long text (its 'overflow: break' + 'width' combo, which
    works on plain axisLabel, does not on radar's axisName), so long project
    names ("Executive Dashboard Platform") get pre-wrapped here instead of
    running past their axis and colliding with the next one."""
    words = name.split(" ")
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) > max_line_len and current:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return "\n".join(lines)


def _period_for(kind: str, year: int) -> tuple[str | None, str | None]:
    if kind == "flow":
        return f"{year}-01-01", f"{year}-12-31"
    if kind == "snapshot_month":
        return f"{year}-12-01", f"{year}-12-31"
    if kind == "snapshot_point":
        return None, f"{year}-12-31"
    raise ValueError(f"unknown kind: {kind}")


def build_business_intelligence_cockpit(
    sem: _Semantic, project_ids: list[str], project_names: dict[str, str]
) -> dict:
    log("Business Intelligence: resolving each project's primary KPI (current + prior year)...")
    per_project = {}
    for pid in project_ids:
        spec = BI_PROJECT_KPIS[pid]
        cur_start, cur_end = _period_for(spec["kind"], CURRENT_FY)
        py_start, py_end = _period_for(spec["kind"], CURRENT_FY - 1)
        current = sem.scalar(spec["metric"], period_start=cur_start, period_end=cur_end)
        prior_year = sem.scalar(spec["metric"], period_start=py_start, period_end=py_end)

        # The trend/growth figure: the catalog's own Sales Growth % where
        # this project's metric IS Net Sales (008/011/014), otherwise the
        # exact same "(current - PY) / PY" the catalog applies to Net Sales,
        # just evaluated on this project's own metric -- not a new metric
        # definition, the same period-over-period comparison every one of
        # these numbers already supports.
        if spec.get("trend_metric"):
            growth = sem.scalar(spec["trend_metric"], period_start=cur_start, period_end=cur_end)
        elif current is not None and prior_year:
            growth = (current - prior_year) / prior_year
        else:
            growth = None

        per_project[pid] = {
            "label": spec["label"],
            "value_display": spec["fmt"](current),
            "growth_pct": growth,
            "trend": (
                {
                    "direction": "down" if growth < 0 else "up",
                    "text": f"{_fmt_pct(abs(growth))} vs. PY",
                }
                if growth is not None
                else None
            ),
        }

    kpis = [
        {
            "project_id": pid,
            "label": per_project[pid]["label"],
            "value_display": per_project[pid]["value_display"],
            "trend": per_project[pid]["trend"],
        }
        for pid in BI_HEADLINE_PROJECTS
    ]

    # Radar axis value: each project's own YoY growth %, min-max rescaled to
    # 0-100 across the group. Growth % is dimensionless, so -- unlike the
    # raw KPI values themselves (EUR vs. units vs. headcount) -- it is
    # actually comparable across projects on one shared axis; the group's
    # own spread (its lowest vs. highest grower this year) sets the scale.
    growths = [
        per_project[pid]["growth_pct"]
        for pid in project_ids
        if per_project[pid]["growth_pct"] is not None
    ]
    g_lo, g_hi = (min(growths), max(growths)) if growths else (0.0, 0.0)

    def _radar_score(g: float | None) -> float:
        if g is None:
            return 0.0
        if g_hi == g_lo:
            return 100.0
        return round((g - g_lo) / (g_hi - g_lo) * 100, 1)

    # Radar axes are projects (one per group member), not metrics -- two
    # projects can (and here do: EATP-008/EATP-014 both headline Net Sales)
    # share a KPI label, which would collide as an axis name.
    radar_indicators = [
        {"name": _wrap_label(project_names[pid]), "max": 100} for pid in project_ids
    ]
    radar_values = [_radar_score(per_project[pid]["growth_pct"]) for pid in project_ids]
    radar_meta = [
        {
            "project_id": pid,
            "kpi_label": per_project[pid]["label"],
            "value_display": per_project[pid]["value_display"],
            "trend": per_project[pid]["trend"],
        }
        for pid in project_ids
    ]

    list_rows = [
        {"project_id": pid, "value_display": per_project[pid]["value_display"]}
        for pid in project_ids
    ]

    channel_rows = sem.resolve(
        "net_sales",
        dimensions=["sales_channel.channel_name"],
        period_start=f"{CURRENT_FY}-01-01",
        period_end=f"{CURRENT_FY}-12-31",
    )
    channel_rows = [r for r in channel_rows if r["net_sales"]]
    total_channel_sales = sum(r["net_sales"] for r in channel_rows)
    leading = max(channel_rows, key=lambda r: r["net_sales"]) if channel_rows else None
    insight = (
        f"{leading['sales_channel_channel_name']} channel leads with "
        f"{leading['net_sales'] / total_channel_sales * 100:.1f}% of FY{CURRENT_FY} net sales"
        if leading and total_channel_sales
        else None
    )

    # 1 extra real breakdown of the exact same net_sales metric every KPI
    # above already uses -- by channel, reusing channel_rows already fetched
    # for the insight above. Not a new metric (hard rule 6): same metric
    # name, same FY2025 period, one more `dimensions=[...]` on the identical
    # resolve() call every other project in this group already makes (see
    # EATP-008/app/main.py). Kevin: 4 charts/cockpit was too many and read
    # flat/all-blue -- back to 2 (this group's radar + this), each with
    # real room and, for a donut, real per-slice color instead of one hue.
    extra_charts = [
        {
            "type": "donut",
            "title": f"Net Sales by channel — FY{CURRENT_FY}",
            "data": [
                {"name": r["sales_channel_channel_name"], "value": round(r["net_sales"])}
                for r in channel_rows
            ],
            "center_label": _fmt_eur_m(total_channel_sales),
        },
    ]

    return {
        "kpis": kpis,
        "radar": {"indicators": radar_indicators, "values": radar_values, "meta": radar_meta},
        "list": list_rows,
        "insight": insight,
        "extra_charts": extra_charts,
    }


def build_data_platform_cockpit(project_ids: list[str]) -> dict:
    log("Enterprise Data Platform: reading committed catalog/scorecard/lineage snapshots...")
    projects_dir = REPO_ROOT / "projects"

    # EATP-006 Data Quality Platform -- outputs/scorecard_current.json, same
    # average-of-tables computation as EATP-006/app/main.py's /api/summary.
    scorecard = json.loads(
        (projects_dir / "EATP-006" / "outputs" / "scorecard_current.json").read_text()
    )
    tables = scorecard["tables"]
    dq_score = sum(t["overall_score"] for t in tables.values()) / len(tables) if tables else 0.0
    dq_table_count = len(tables)

    # EATP-003 Enterprise KPI Catalog -- governed metric count, a direct
    # count of docs/catalogs/kpi-catalog.md's own domain table rows (the same
    # file EATP-003's catalog_parser.py parses).
    catalog_text = (REPO_ROOT / "docs" / "catalogs" / "kpi-catalog.md").read_text()
    domain_section = catalog_text.split("## Contested definitions")[0]
    metric_rows = [
        line
        for line in domain_section.splitlines()
        if line.startswith("| ")
        and not line.startswith("| Metric ")
        and not line.startswith("|---")
    ]
    metric_count = len(metric_rows)

    # EATP-004 Enterprise Metadata Catalog -- outputs/metadata_snapshot.json,
    # same coverage() computation as EATP-004/src/store/store.py.
    metadata = json.loads(
        (projects_dir / "EATP-004" / "outputs" / "metadata_snapshot.json").read_text()
    )
    total_tables = len(metadata["tables"])
    documented_tables = sum(1 for t in metadata["tables"] if t.get("description"))

    # EATP-007 Enterprise Data Lineage Framework -- outputs/lineage_graph.json,
    # same node/edge counts as EATP-007/app/main.py's /api/stats.
    lineage = json.loads((projects_dir / "EATP-007" / "outputs" / "lineage_graph.json").read_text())
    edge_count = len(lineage["edges"])

    kpis = [
        {
            "project_id": "EATP-003",
            "label": "Metrics Governed",
            "value_display": _fmt_int(metric_count),
            "trend": None,
        },
        {
            "project_id": "EATP-004",
            "label": "Tables Cataloged",
            "value_display": _fmt_int(total_tables),
            "trend": None,
        },
        {
            "project_id": "EATP-006",
            "label": "Data Quality Score",
            "value_display": f"{dq_score:.1f}%",
            "trend": None,
        },
        {
            "project_id": "EATP-007",
            "label": "Lineage Edges Mapped",
            "value_display": _fmt_int(edge_count),
            "trend": None,
        },
    ]

    value_display_by_id = {
        "EATP-003": f"{metric_count} metrics",
        "EATP-004": f"{total_tables} tables",
        "EATP-006": f"{dq_score:.1f}% score",
        "EATP-007": f"{edge_count:,} edges",
    }
    list_rows = [
        {
            "project_id": pid,
            "value_display": value_display_by_id.get(pid),
            "has_value": pid in value_display_by_id,
        }
        for pid in project_ids
        if pid != PORTAL_ID
    ]

    insight = (
        f"{documented_tables} of {total_tables} warehouse tables fully documented, "
        f"averaging a {dq_score:.1f}% data quality score across {dq_table_count} scored tables"
    )

    # 3 extra real breakdowns of the same 3 snapshot files above -- not new
    # metrics, just grouping the per-table detail that file already carries
    # instead of collapsing straight to one number. Kevin: 4 charts/cockpit
    # was too many and read flat/all-blue -- back to 2 (this group's gauge +
    # this, deepening the exact same Data Quality Score the gauge already
    # shows, now recolored per-bar instead of one hue).
    scores_by_domain = defaultdict(list)
    for t in tables.values():
        scores_by_domain[t["domain"]].append(t["overall_score"])
    # Top 5 by score, not all 8 -- verified visually with Playwright that
    # 6-8 category rows in this tile's height leaves ECharts' own
    # overlap-avoidance thinning most of the axis labels unrendered.
    domain_order = sorted(
        scores_by_domain, key=lambda d: -sum(scores_by_domain[d]) / len(scores_by_domain[d])
    )[:5]

    extra_charts = [
        {
            "type": "bar",
            "title": "Data Quality Score by domain, top 5",
            "horizontal": True,
            "value_format": "pct",
            "categories": domain_order,
            "series": [
                {
                    "name": "Score",
                    "data": [
                        round(sum(scores_by_domain[d]) / len(scores_by_domain[d]), 1)
                        for d in domain_order
                    ],
                }
            ],
        },
    ]

    return {
        "kpis": kpis,
        "gauge": {
            "value": round(dq_score, 1),
            "label": "Data Quality Score",
            "source_project_id": "EATP-006",
        },
        "list": list_rows,
        "insight": insight,
        "extra_charts": extra_charts,
    }


def _fmt_eur_auto(v: float) -> str:
    return f"€{v / 1e6:.2f}M" if abs(v) >= 1e6 else f"€{v / 1e3:.0f}K"


def _read_csv_dicts(path: Path) -> list[dict]:
    with path.open() as f:
        return list(csv.DictReader(f))


# Each Advanced Analytics project uses a different technique (forecasting,
# clustering, simulation, econometrics) with no shared "Summary" page like
# Business Intelligence's -- so unlike BI_PROJECT_KPIS, there is no single
# metric name reused across all 6. Instead every project gets its own
# function returning the same shape: a confidence/accuracy % (bubble x), an
# impact % (bubble y, see each function's own comment for why it's a real,
# already-computed percentage and not a re-scaled invented one), and a scope
# count (bubble size). Every number is read from that project's own
# committed outputs/ file -- the same backtest_summary.csv, stability_report
# .csv etc. its own charter's Acceptance criteria already requires it to
# produce, never a figure invented for this cockpit.
def _aa_forecasting_project(
    projects_dir: Path, project_id: str, category_col: str, baseline_model: str, label: str
) -> dict:
    rows = _read_csv_dicts(projects_dir / project_id / "outputs" / "backtest_summary.csv")
    overall = [r for r in rows if r[category_col] == "ALL" and r["horizon"] == "0"]
    # Some projects backtest more than one candidate model (016 also reports
    # holt_winters alongside lightgbm) -- "the chosen model" is whichever
    # non-baseline candidate actually wins on WAPE, not just the first row.
    candidates = [r for r in overall if r["model"] != baseline_model]
    chosen = min(candidates, key=lambda r: float(r["wape"]))
    baseline = next(r for r in overall if r["model"] == baseline_model)
    wape = float(chosen["wape"])
    baseline_wape = float(baseline["wape"])
    confidence_pct = max(0.0, 1 - wape) * 100
    impact_pct = max(0.0, (baseline_wape - wape) / baseline_wape * 100) if baseline_wape else 0.0
    scope = int(chosen["n"])
    return {
        "label": label,
        "value_display": f"{confidence_pct:.1f}%",
        "confidence_pct": round(confidence_pct, 1),
        "impact_pct": round(impact_pct, 1),
        "impact_note": f"{impact_pct:.1f}% lower error than the {baseline_model.replace('_', ' ')} baseline",
        "scope": scope,
        "scope_note": f"{scope:,} backtested weeks",
    }


def _aa_customer_segmentation(projects_dir: Path) -> dict:
    project_dir = projects_dir / "EATP-018"
    stability_rows = _read_csv_dicts(project_dir / "outputs" / "stability_report.csv")
    stability_values = [float(r["pct_customers_unchanged"]) for r in stability_rows]
    confidence_pct = sum(stability_values) / len(stability_values) * 100

    cluster_rows = _read_csv_dicts(project_dir / "outputs" / "cluster_profile.csv")
    total_customers = sum(int(r["customer_count"]) for r in cluster_rows)
    top = max(cluster_rows, key=lambda r: float(r["revenue_share"]))
    impact_pct = float(top["revenue_share"]) * 100

    return {
        "label": "Segment Stability",
        "value_display": f"{confidence_pct:.1f}%",
        "confidence_pct": round(confidence_pct, 1),
        "impact_pct": round(impact_pct, 1),
        "impact_note": f"top segment ({top['segment_name']}, {float(top['customer_share']) * 100:.1f}% of customers) drives {impact_pct:.1f}% of net sales",
        "scope": total_customers,
        "scope_note": f"{total_customers:,} customers segmented",
        "insight_extra": {
            "segment_name": top["segment_name"],
            "customer_share_pct": round(float(top["customer_share"]) * 100, 1),
            "revenue_share_pct": round(impact_pct, 1),
        },
    }


def _aa_inventory_optimization(projects_dir: Path) -> dict:
    rows = _read_csv_dicts(projects_dir / "EATP-019" / "outputs" / "simulation_curve.csv")
    at_target = {r["csl_target"]: r for r in rows if r["abc_class"] == "ALL"}
    chosen = at_target["0.95"]
    ceiling = at_target["0.99"]
    confidence_pct = float(chosen["achieved_service_level"]) * 100
    ceiling_value = float(ceiling["avg_inventory_value_eur"])
    chosen_value = float(chosen["avg_inventory_value_eur"])
    impact_pct = (
        max(0.0, (ceiling_value - chosen_value) / ceiling_value * 100) if ceiling_value else 0.0
    )
    scope = int(chosen["n_series"])
    return {
        "label": "Service Level Achieved",
        "value_display": f"{confidence_pct:.1f}%",
        "confidence_pct": round(confidence_pct, 1),
        "impact_pct": round(impact_pct, 1),
        "impact_note": f"{impact_pct:.1f}% less inventory value than the 99% service-level ceiling, at a comparable achieved service level",
        "scope": scope,
        "scope_note": f"{scope:,} SKU-location series simulated",
    }


def _aa_pricing_optimization(sem: _Semantic, projects_dir: Path) -> dict:
    import duckdb

    con = duckdb.connect()
    project_dir = projects_dir / "EATP-020"
    elasticity = con.execute(
        f"select is_plausible, n_obs from read_parquet('{project_dir / 'outputs' / 'elasticity_by_category.parquet'}')"
    ).fetchall()
    plausible_frac = sum(1 for row in elasticity if row[0]) / len(elasticity)
    confidence_pct = plausible_frac * 100
    scope = sum(row[1] for row in elasticity)

    margin_total = con.execute(
        f"select sum(margin_change_eur) from read_parquet('{project_dir / 'outputs' / 'margin_opportunity.parquet'}')"
    ).fetchone()[0]
    con.close()

    gross_profit_fy2025 = sem.scalar(
        "gross_profit", period_start=f"{CURRENT_FY}-01-01", period_end=f"{CURRENT_FY}-12-31"
    )
    impact_pct = margin_total / gross_profit_fy2025 * 100 if gross_profit_fy2025 else 0.0

    return {
        "label": "Margin Opportunity",
        "value_display": _fmt_eur_auto(margin_total),
        "confidence_pct": round(confidence_pct, 1),
        "impact_pct": round(impact_pct, 1),
        "impact_note": f"{_fmt_eur_auto(margin_total)} in modeled margin opportunity -- {impact_pct:.1f}% of FY{CURRENT_FY} gross profit",
        "scope": int(scope),
        "scope_note": f"{int(scope):,} price-week observations across 12 categories",
    }


AA_HEADLINE_PROJECTS = ("EATP-016", "EATP-018", "EATP-019", "EATP-020")


def _aa_extra_charts(projects_dir: Path) -> list[dict]:
    """1 more real chart from EATP-018's own committed cluster_profile.csv --
    same file already read above for the bubble/KPIs, a different column of
    it, never a new metric. Kevin: 4 charts/cockpit was too many and read
    flat/all-blue -- back to 2 (this group's bubble, already multi-color,
    + this donut, also multi-color per slice)."""
    # revenue_share per cluster, rolled up from 10 individual clusters to 3
    # groups by their own already-assigned segment_name prefix ("Category
    # Specialists -- X") -- 10 raw slices would be illegible at this tile
    # size, and this is the same "Loyal Customers vs. everyone else" framing
    # the group's own insight sentence already uses.
    cluster_rows = _read_csv_dicts(projects_dir / "EATP-018" / "outputs" / "cluster_profile.csv")
    segment_groups: dict[str, float] = defaultdict(float)
    for r in cluster_rows:
        name = r["segment_name"]
        bucket = "Category Specialists" if name.startswith("Category Specialists") else name
        segment_groups[bucket] += float(r["revenue_share"])
    # "Other" absorbs Core Regulars / Dormant -- individually under 4% of
    # revenue each, not worth their own slice next to an 85% leader.
    other_groups = {"Core Regulars", "Dormant / Never Active"}
    segment_data = {"Loyal Customers": 0.0, "Category Specialists": 0.0, "Other": 0.0}
    for bucket, share in segment_groups.items():
        key = "Other" if bucket in other_groups else bucket
        segment_data[key] = segment_data.get(key, 0.0) + share

    return [
        {
            "type": "donut",
            "title": "Revenue share by customer segment — EATP-018",
            "data": [
                {"name": name, "value": round(share * 100, 1)}
                for name, share in segment_data.items()
                if share > 0
            ],
            "center_label": f"{segment_data['Loyal Customers'] * 100:.0f}%",
        },
    ]


def build_advanced_analytics_cockpit(
    sem: _Semantic, project_ids: list[str], project_names: dict[str, str]
) -> dict:
    log(
        "Advanced Analytics: reading each project's own committed backtest/simulation/elasticity outputs..."
    )
    projects_dir = REPO_ROOT / "projects"

    per_project = {
        "EATP-016": _aa_forecasting_project(
            projects_dir,
            "EATP-016",
            "category",
            "seasonal_naive",
            "Forecast Error Cut vs. Baseline",
        ),
        "EATP-017": _aa_forecasting_project(
            projects_dir, "EATP-017", "is_promo_week", "naive", "Forecast Error Cut vs. Baseline"
        ),
        "EATP-018": _aa_customer_segmentation(projects_dir),
        "EATP-019": _aa_inventory_optimization(projects_dir),
        "EATP-020": _aa_pricing_optimization(sem, projects_dir),
        "EATP-021": _aa_forecasting_project(
            projects_dir,
            "EATP-021",
            "series_type",
            "seasonal_naive",
            "Forecast Error Cut vs. Baseline",
        ),
    }

    kpis = [
        {
            "project_id": pid,
            "label": per_project[pid]["label"],
            "value_display": per_project[pid]["value_display"],
            "trend": None,
        }
        for pid in AA_HEADLINE_PROJECTS
    ]

    bubble_data = [
        {
            "project_id": pid,
            "name": project_names[pid],
            "x": per_project[pid]["confidence_pct"],
            "y": per_project[pid]["impact_pct"],
            "size": per_project[pid]["scope"],
            "impact_note": per_project[pid]["impact_note"],
            "scope_note": per_project[pid]["scope_note"],
        }
        for pid in project_ids
    ]

    list_rows = [
        {"project_id": pid, "value_display": per_project[pid]["value_display"]}
        for pid in project_ids
    ]

    seg = per_project["EATP-018"]["insight_extra"]
    insight = (
        f"{seg['segment_name']} customers ({seg['customer_share_pct']}% of the base) "
        f"drive {seg['revenue_share_pct']}% of FY{CURRENT_FY} net sales"
    )

    return {
        "kpis": kpis,
        "bubble": bubble_data,
        "list": list_rows,
        "insight": insight,
        "extra_charts": _aa_extra_charts(projects_dir),
    }


# Artificial Intelligence group: the deliberate exception to every other
# group's chart-based central visual. Every one of these 5 projects' own
# interface is pre-authored example scenarios (docs/adr/ADR-016 -- the same
# "written during development, not generated live" precedent as every other
# scenario library in the platform), so the cockpit's central visual is a
# gallery of real excerpts pulled straight from each project's own
# data/scenarios.json -- never a chart standing in for content that doesn't
# chart well, and never invented dialogue.
def _ai_load_scenarios(projects_dir: Path, project_id: str) -> list[dict]:
    return json.loads((projects_dir / project_id / "data" / "scenarios.json").read_text())


def _ai_gallery_cards(projects_dir: Path) -> list[dict]:
    copilot = _ai_load_scenarios(projects_dir, "EATP-022")
    turn = copilot[0]["turns"][0]
    turn_value = turn["rows"][0][turn["metric"]]
    turn_display = f"{turn_value * 100:.1f}%" if "pct" in turn["metric"] else f"{turn_value:,.0f}"

    exec_assistant = _ai_load_scenarios(projects_dir, "EATP-023")
    briefing = exec_assistant[0]

    nl_analytics = _ai_load_scenarios(projects_dir, "EATP-024")
    nlq = nl_analytics[0]
    nlq_value = nlq["rows"][0][nlq["metric"]]
    nlq_display = f"€{nlq_value / 1e6:.2f}M" if nlq_value >= 1e4 else f"{nlq_value:,.1f}"
    period = f" ({nlq['period_label']})" if nlq.get("period_label") else ""

    recs = _ai_load_scenarios(projects_dir, "EATP-025")
    rec = recs[0]

    decisions = _ai_load_scenarios(projects_dir, "EATP-026")
    decision = decisions[0]

    return [
        {
            "project_id": "EATP-022",
            "kind": "Chat Q&A",
            "prompt": turn["question"],
            "response": f"{turn['metric_display_name']}: {turn_display}",
        },
        {
            "project_id": "EATP-023",
            "kind": "Executive Briefing",
            "prompt": f"{briefing['role_title']} — week of {briefing['week_start']}",
            "response": briefing["narrative"]["lead"],
        },
        {
            "project_id": "EATP-024",
            "kind": "NL Query",
            "prompt": nlq["question"],
            "response": f"{nlq['metric_display_name']}: {nlq_display}{period}",
        },
        {
            "project_id": "EATP-025",
            "kind": "Recommendation",
            "prompt": rec["customer_display"],
            "response": f"{rec['recommended_action']} (confidence: {rec['confidence_level']}, {rec['confidence_pct']:.0f}%)",
        },
        {
            "project_id": "EATP-026",
            "kind": "What-if Simulation",
            "prompt": decision["question_en"],
            "response": decision["result"]["recommendation"],
        },
    ]


def build_artificial_intelligence_cockpit(project_ids: list[str]) -> dict:
    log("Artificial Intelligence: reading each project's own committed scenarios.json...")
    projects_dir = REPO_ROOT / "projects"

    scenario_counts = {pid: len(_ai_load_scenarios(projects_dir, pid)) for pid in project_ids}
    total_scenarios = sum(scenario_counts.values())

    roles_briefed = len({s["role_title"] for s in _ai_load_scenarios(projects_dir, "EATP-023")})

    rec_scenarios = _ai_load_scenarios(projects_dir, "EATP-025")
    avg_confidence = sum(s["confidence_pct"] for s in rec_scenarios) / len(rec_scenarios)

    # 3, not 4 -- a 4th card would mean inventing a metric to fill the row
    # (see charter: "usa menos ... nunca inventes una métrica para llenar el
    # espacio"), and these 3 are the only group-wide facts that are both
    # real and honestly comparable across all 5 projects.
    kpis = [
        {
            "project_id": None,
            "label": "Pre-authored Scenarios",
            "value_display": str(total_scenarios),
            "trend": None,
        },
        {
            "project_id": "EATP-023",
            "label": "C-Suite Roles Briefed",
            "value_display": str(roles_briefed),
            "trend": None,
        },
        {
            "project_id": "EATP-025",
            "label": "Avg. Recommendation Confidence",
            "value_display": f"{avg_confidence:.1f}%",
            "trend": None,
        },
    ]

    gallery = _ai_gallery_cards(projects_dir)

    list_rows = [
        {"project_id": pid, "value_display": f"{scenario_counts[pid]} scenarios"}
        for pid in project_ids
    ]

    insight = (
        f"{total_scenarios} pre-authored scenarios across {len(project_ids)} AI applications, "
        f"briefing all {roles_briefed} C-suite roles from the same real metrics as Business Intelligence"
    )

    return {"kpis": kpis, "gallery": gallery, "list": list_rows, "insight": insight}


def build() -> dict:
    projects = []
    for row in parse_roadmap_projects():
        project_id = row["id"]
        projects.append(
            {
                **row,
                "objective": parse_objective(project_id),
                "port": port_for(project_id),
                "category_slug": category_slug(row["category"]),
                "has_app": project_id not in NO_APP_PROJECTS,
            }
        )

    groups = [
        {
            "category": category,
            "slug": category_slug(category),
            "projects": [p["id"] for p in projects if p["category"] == category],
        }
        for category in CATEGORY_ORDER
    ]

    # Group cockpit data -- all 4 groups now built.
    project_names = {p["id"]: p["name"] for p in projects}
    sem = _Semantic()
    try:
        for g in groups:
            if g["slug"] == "enterprise-data-platform":
                g["cockpit"] = build_data_platform_cockpit(g["projects"])
            elif g["slug"] == "business-intelligence":
                g["cockpit"] = build_business_intelligence_cockpit(
                    sem, g["projects"], project_names
                )
            elif g["slug"] == "advanced-analytics":
                g["cockpit"] = build_advanced_analytics_cockpit(sem, g["projects"], project_names)
            elif g["slug"] == "artificial-intelligence":
                g["cockpit"] = build_artificial_intelligence_cockpit(
                    [pid for pid in g["projects"] if pid != PORTAL_ID]
                )
            else:
                g["cockpit"] = None
    finally:
        sem.close()

    platform_stats = {
        "total_projects": len(projects),
        "done_projects": sum(1 for p in projects if p["status"] == "Done"),
        "stores": parameters.TOTAL_STORES,
        "countries": len(parameters.COUNTRIES),
        "active_skus": parameters.ACTIVE_SKUS,
        "employees": parameters.EMPLOYEES,
        "net_revenue_eur": parameters.NET_REVENUE_EUR,
    }

    return {"projects": projects, "groups": groups, "platform_stats": platform_stats}


def main() -> None:
    data = build()
    OUTPUT_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    log(
        f"Wrote {len(data['projects'])} projects across {len(data['groups'])} groups to {OUTPUT_PATH}"
    )


if __name__ == "__main__":
    main()
