"""Top-level entry point: metric name + dimensions + filters -> rows.

Dispatches on the metric's type:
  alias            resolves the target metric instead.
  base / ratio      builds one SQL query (builder.py) and runs it.
  computed          hands off to a named function in engine.computed —
                    logic that doesn't reduce to a single grouped aggregate.
"""

from __future__ import annotations

import duckdb

from bramvel_platform.semantic.engine.builder import (
    MetricNotAvailableError,
    QueryRequest,
    build_sql,
)
from bramvel_platform.semantic.engine.registry import Metric, load_registry

_REGISTRY = None


def get_registry() -> dict[str, Metric]:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = load_registry()
    return _REGISTRY


class UnknownMetricError(Exception):
    pass


def resolve(
    con: duckdb.DuckDBPyConnection, request: QueryRequest, registry: dict[str, Metric] | None = None
) -> list[dict]:
    registry = registry or get_registry()
    metric = registry.get(request.metric)
    if metric is None:
        raise UnknownMetricError(f"Unknown metric: {request.metric!r}")
    if not metric.is_available:
        raise MetricNotAvailableError(
            f"Metric {metric.name!r} is not available: {metric.blocked_reason}"
        )

    if metric.type == "alias":
        aliased = registry[metric.alias_of]
        aliased_request = QueryRequest(
            metric=aliased.name,
            dimensions=request.dimensions,
            filters=request.filters,
            period_start=request.period_start,
            period_end=request.period_end,
            time_semantics=request.time_semantics,
        )
        rows = resolve(con, aliased_request, registry)
        return [
            {**{k: v for k, v in row.items() if k != aliased.name}, metric.name: row[aliased.name]}
            for row in rows
        ]

    if metric.type == "computed":
        from bramvel_platform.semantic.engine import computed

        fn = getattr(computed, metric.computed)
        return fn(con, request, registry)

    sql = build_sql(metric, request)
    # A fresh cursor, not `con` itself: `con` is one long-lived connection shared
    # across concurrent request threads (FastAPI runs sync route handlers in a
    # threadpool), and DuckDBPyConnection.execute() mutates that connection's own
    # result state and returns `self` -- calling it twice on `con` gave a second,
    # unrelated concurrent query's results a chance to land between the
    # `.description` read and the `.fetchall()` read, mismatching columns to rows.
    # `con.cursor()` is DuckDB's documented way to get an execution context no
    # other thread touches.
    cur = con.cursor().execute(sql)
    columns = [d[0] for d in cur.description]
    return [dict(zip(columns, row, strict=True)) for row in cur.fetchall()]
