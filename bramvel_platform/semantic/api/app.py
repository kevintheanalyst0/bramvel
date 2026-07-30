"""The semantic layer's FastAPI service (ADR-008 / EATP-002 charter scope).

Power BI, Python models and AI services all call this — or its /query
endpoint's SQL indirectly via the DAX exporter — instead of re-implementing a
metric formula. Reads the `core` schema of the same dev DuckDB warehouse
EATP-001 built, in-process (consistent with "development runs entirely on
DuckDB", docs/architecture/physical.md), opened read-only so it never
contends with a concurrent `dbt build`.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from bramvel_platform.lib.db import get_duckdb_connection
from bramvel_platform.semantic.engine.builder import (
    MetricNotAvailableError,
    QueryRequest,
    SemiAdditiveError,
    UnknownDimensionError,
)
from bramvel_platform.semantic.engine.registry import load_registry
from bramvel_platform.semantic.engine.resolver import UnknownMetricError, resolve
from bramvel_platform.semantic.engine.schema import DIMENSION_TABLES

_state: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    _state["registry"] = load_registry()
    _state["con"] = get_duckdb_connection(read_only=True)
    try:
        yield
    finally:
        _state["con"].close()


app = FastAPI(
    title="Bramvel Semantic Layer",
    description="Governed metric definitions — one number per metric, everywhere (ADR-008).",
    lifespan=lifespan,
)


class MetricOut(BaseModel):
    name: str
    display_name: str
    domain: str
    grain: str
    status: str
    blocked_reason: str | None = None
    notes: str | None = None


class DimensionOut(BaseModel):
    table: str
    columns: list[str]


class QueryBody(BaseModel):
    metric: str
    dimensions: list[str] = Field(default_factory=list)
    filters: dict = Field(default_factory=dict)
    period_start: str | None = None
    period_end: str | None = None
    time_semantics: str | None = None


@app.get("/metrics", response_model=list[MetricOut])
def list_metrics(domain: str | None = None, status: str | None = None) -> list[MetricOut]:
    """Every metric in the registry — including blocked ones, with their reason."""
    metrics = _state["registry"].values()
    if domain:
        metrics = [m for m in metrics if m.domain == domain]
    if status:
        metrics = [m for m in metrics if m.status == status]
    return [
        MetricOut(
            name=m.name,
            display_name=m.display_name,
            domain=m.domain,
            grain=m.grain,
            status=m.status,
            blocked_reason=m.blocked_reason,
            notes=m.notes,
        )
        for m in metrics
    ]


@app.get("/dimensions", response_model=dict[str, DimensionOut])
def list_dimensions() -> dict[str, DimensionOut]:
    """The conformed dimensions available to group or filter by, with their columns."""
    con = _state["con"]
    result = {}
    for short_name, table in DIMENSION_TABLES.items():
        rows = con.execute(
            "select column_name from information_schema.columns "
            "where table_schema = 'core' and table_name = ? order by ordinal_position",
            [table],
        ).fetchall()
        result[short_name] = DimensionOut(table=table, columns=[r[0] for r in rows])
    return result


@app.post("/query")
def query(body: QueryBody) -> dict:
    """Resolve one metric at the requested grain — the single entry point every consumer shares."""
    request = QueryRequest(**body.model_dump())
    try:
        rows = resolve(_state["con"], request, _state["registry"])
    except UnknownMetricError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except MetricNotAvailableError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except SemiAdditiveError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except UnknownDimensionError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"metric": body.metric, "rows": rows}
