"""EATP-006's quality scorecard dashboard -- FastAPI API + static UI.

Serves entirely from the committed snapshot (outputs/scorecard_current.json,
outputs/issues.json) written by run_scorecard.py -- no DuckDB connection or
dbt artefacts touched at request time, same principle as EATP-004's catalog:
`uv run pytest projects/EATP-006` runs against the committed fixtures, no
live warehouse required.

docs/governance/visualization-guide.md, EATP-006: "Primary: quality gauge.
Secondary: radar chart, time-series score evolution, failed-rules list,
quality by domain." All four secondary views plus the gauge are on this one
page -- charts are hand-rolled inline SVG (no charting library on the
approved stack, docs/governance/stack.md, and none is needed at this scale).
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent  # projects/EATP-006
REPO_ROOT = PROJECT_DIR.parents[1]
OUTPUTS_DIR = PROJECT_DIR / "outputs"
STATIC_DIR = APP_DIR / "static"
DESIGN_DIR = REPO_ROOT / "platform" / "design"

DIMENSION_ORDER = (
    "completeness",
    "uniqueness",
    "validity",
    "referential_integrity",
    "consistency",
    "timeliness",
    "accuracy",
)

_state: dict = {}


def _load() -> None:
    _state["current"] = json.loads((OUTPUTS_DIR / "scorecard_current.json").read_text())
    _state["issues"] = json.loads((OUTPUTS_DIR / "issues.json").read_text())


_load()

app = FastAPI(
    title="Bramvel Enterprise Data Quality Platform",
    description="Quality scorecard, 12-week trend and issue log across every core/mdm table (EATP-006).",
)


@app.get("/api/summary")
def summary() -> dict:
    current = _state["current"]
    tables = current["tables"]
    n = len(tables)
    overall = sum(t["overall_score"] for t in tables.values()) / n if n else 0.0

    dimension_avg = {
        d: sum(t["scores"][d] for t in tables.values()) / n if n else 0.0 for d in DIMENSION_ORDER
    }

    status_counts = {"pass": 0, "warn": 0, "fail": 0}
    for t in tables.values():
        for s in t["statuses"].values():
            status_counts[s] += 1

    domains: dict[str, list[float]] = {}
    for t in tables.values():
        domains.setdefault(t["domain"], []).append(t["overall_score"])
    by_domain = [
        {"domain": d, "avg_score": sum(scores) / len(scores), "table_count": len(scores)}
        for d, scores in sorted(domains.items())
    ]

    trend_by_week: dict[str, list[float]] = {}
    for t in tables.values():
        for point in t["trend"]:
            trend_by_week.setdefault(point["week_ending"], []).append(point["overall_score"])
    overall_trend = [
        {"week_ending": week, "overall_score": sum(scores) / len(scores)}
        for week, scores in sorted(trend_by_week.items())
    ]

    return {
        "computed_at": current["computed_at"],
        "hours_since_load": current["hours_since_load"],
        "table_count": n,
        "overall_score": overall,
        "dimension_avg": dimension_avg,
        "status_counts": status_counts,
        "by_domain": by_domain,
        "overall_trend": overall_trend,
        "open_issue_count": len(_state["issues"]["open"]),
        "accepted_issue_count": len(_state["issues"]["accepted"]),
    }


@app.get("/api/tables")
def list_tables() -> list[dict]:
    current = _state["current"]
    return [
        {
            "name": name,
            "kind": t["kind"],
            "domain": t["domain"],
            "row_count": t["row_count"],
            "overall_score": t["overall_score"],
            "scores": t["scores"],
            "statuses": t["statuses"],
        }
        for name, t in sorted(
            current["tables"].items(), key=lambda kv: (kv[1]["domain"], -kv[1]["overall_score"])
        )
    ]


@app.get("/api/tables/{name}")
def get_table(name: str) -> dict:
    current = _state["current"]
    t = current["tables"].get(name)
    if t is None:
        raise HTTPException(status_code=404, detail=f"Unknown table: {name}")
    return {"name": name, **t}


@app.get("/api/issues")
def issues() -> dict:
    return _state["issues"]


# docs/governance/design-system.md: "No project defines its own colors,
# fonts, or chart styling." -- served from the platform's own design
# directory rather than copied into this project.
app.mount("/design", StaticFiles(directory=str(DESIGN_DIR)), name="design")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
