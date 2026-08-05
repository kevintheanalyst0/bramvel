"""EATP-018's Customer Segmentation dashboard -- FastAPI + Apache ECharts.

Reads mart_customer.customer_segment (this project's own mart) and this
project's own outputs/ files directly -- a clustering/RFM assignment is a
model output, not a governed semantic-layer metric, same precedent
EATP-016/017 set for their forecast dashboards. docs/architecture/
platform.md: "Consumers read core and mart_* only" still holds for the
mart; outputs/*.csv|parquet are this project's own diagnostics, the same
role EATP-016/017's outputs/*.csv play for their own dashboards.

visualization-guide.md's EATP-018 mapping: "Primary: scatter plot,
ML-generated clusters." The scatter plot's coordinates are a 2D PCA
projection of the same scaled features the KMeans model clusters on
(computed once in run_pipeline.py, not recomputed per request).
"""

from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from pathlib import Path

import duckdb
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent  # projects/EATP-018
REPO_ROOT = PROJECT_DIR.parents[1]
STATIC_DIR = APP_DIR / "static"
DESIGN_DIR = REPO_ROOT / "platform" / "design"
OUTPUT_DIR = PROJECT_DIR / "outputs"

sys.path.insert(0, str(REPO_ROOT))

from bramvel_platform.lib.db import get_duckdb_connection  # noqa: E402
from bramvel_platform.lib.parameters import HISTORY_END, HISTORY_START  # noqa: E402

_state: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    _state["con"] = get_duckdb_connection(read_only=True)
    try:
        yield
    finally:
        _state["con"].close()


app = FastAPI(
    title="Bramvel Customer Segmentation",
    description="EATP-018 -- RFM baseline and behavioural clustering of the customer base.",
    lifespan=lifespan,
)


def _query(sql: str, params: list | None = None) -> list[dict]:
    cur: duckdb.DuckDBPyConnection = _state["con"].cursor()
    result = cur.execute(sql, params or [])
    columns = [d[0] for d in result.description]
    return [dict(zip(columns, row, strict=True)) for row in result.fetchall()]


def _mart_built() -> bool:
    schemas = {
        r["table_schema"]
        for r in _query("select distinct table_schema from information_schema.tables")
    }
    if "mart_customer" not in schemas:
        return False
    tables = {
        r["table_name"]
        for r in _query(
            "select table_name from information_schema.tables where table_schema = 'mart_customer'"
        )
    }
    return "customer_segment" in tables


def _read_output_csv(name: str) -> list[dict]:
    path = OUTPUT_DIR / name
    if not path.exists():
        return []
    cur = _state["con"].cursor()
    result = cur.execute(f"select * from read_csv_auto('{path}')")
    columns = [d[0] for d in result.description]
    return [dict(zip(columns, row, strict=True)) for row in result.fetchall()]


@app.get("/api/meta")
def meta() -> dict:
    built = _mart_built()
    n_customers = None
    if built:
        n_customers = _query("select count(*) as n from mart_customer.customer_segment")[0]["n"]
    silhouette = _read_output_csv("silhouette_scores.csv")
    stability = _read_output_csv("stability_report.csv")
    pareto_rows = _read_output_csv("pareto_check.csv")
    pca_rows = _read_output_csv("pca_explained_variance.csv")

    chosen_k = None
    chosen_silhouette = None
    if silhouette:
        best = max(silhouette, key=lambda r: r["silhouette_score"])
        chosen_k, chosen_silhouette = int(best["k"]), best["silhouette_score"]

    avg_stability = None
    min_stability = None
    if stability:
        vals = [r["pct_customers_unchanged"] for r in stability]
        avg_stability = sum(vals) / len(vals)
        min_stability = min(vals)

    pca_variance = None
    if pca_rows:
        pca_variance = sum(r["explained_variance_ratio"] for r in pca_rows)

    return {
        "available": built,
        "n_customers": n_customers,
        "history_start": str(HISTORY_START),
        "history_end": str(HISTORY_END),
        "profile": "dev",
        "chosen_k": chosen_k,
        "chosen_silhouette": chosen_silhouette,
        "avg_stability": avg_stability,
        "min_stability": min_stability,
        "pareto": pareto_rows[0] if pareto_rows else None,
        "pca_variance_explained": pca_variance,
    }


@app.get("/api/segments")
def segments() -> dict:
    rows = _read_output_csv("cluster_profile.csv")
    return {"available": bool(rows), "rows": rows}


@app.get("/api/rfm")
def rfm() -> dict:
    rows = _read_output_csv("rfm_segment_summary.csv")
    return {"available": bool(rows), "rows": rows}


@app.get("/api/silhouette")
def silhouette() -> dict:
    rows = _read_output_csv("silhouette_scores.csv")
    return {"available": bool(rows), "rows": sorted(rows, key=lambda r: r["k"])}


@app.get("/api/stability")
def stability() -> dict:
    rows = _read_output_csv("stability_report.csv")
    return {"available": bool(rows), "rows": rows}


SCATTER_SAMPLE_CAP = 1200  # points per cluster series -- keeps the browser render smooth without misrepresenting share


@app.get("/api/scatter")
def scatter() -> dict:
    path = OUTPUT_DIR / "scatter_coordinates.parquet"
    profile_rows = _read_output_csv("cluster_profile.csv")
    if not path.exists() or not profile_rows:
        return {"available": False}

    name_by_cluster = {int(r["cluster"]): r["segment_name"] for r in profile_rows}
    cur = _state["con"].cursor()
    result = cur.execute(f"select * from read_parquet('{path}')")
    columns = [d[0] for d in result.description]
    rows = [dict(zip(columns, row, strict=True)) for row in result.fetchall()]

    by_cluster: dict[int, list] = {}
    for r in rows:
        by_cluster.setdefault(int(r["cluster_segment_id"]), []).append(
            [round(r["pca_x"], 3), round(r["pca_y"], 3)]
        )

    series = []
    for cluster_id, points in by_cluster.items():
        if len(points) > SCATTER_SAMPLE_CAP:
            step = len(points) / SCATTER_SAMPLE_CAP
            points = [points[int(i * step)] for i in range(SCATTER_SAMPLE_CAP)]
        series.append(
            {
                "name": name_by_cluster.get(cluster_id, f"Cluster {cluster_id}"),
                "point_count": len(points),
                "total_count": sum(1 for r in rows if int(r["cluster_segment_id"]) == cluster_id),
                "data": points,
            }
        )
    series.sort(key=lambda s: s["total_count"], reverse=True)
    return {"available": True, "series": series}


app.mount("/design", StaticFiles(directory=str(DESIGN_DIR)), name="design")
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
