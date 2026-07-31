# Semantic layer (EATP-002)

Governed metric definitions — one number per metric, everywhere (ADR-008).
`engine/` resolves a metric + dimensions + filters into SQL (or a computed
Python function) against the `core` schema; `api/app.py` exposes it as a
FastAPI service (`GET /metrics`, `GET /dimensions`, `POST /query`);
`registry/*.yaml` holds every metric definition, copied verbatim from
`docs/catalogs/kpi-catalog.md`.

No intermediate exporter. Per ADR-015, dashboards (EATP-008 onward) call
`bramvel_platform.semantic.engine.resolver.resolve()` directly — the same
function `POST /query` calls — or the HTTP API itself. There is nothing to
regenerate: a dashboard is just another consumer, exactly like the API's own
callers, never a re-implementation of a formula. `exporters/` (a Power BI DAX
generator) was removed for the same reason the ADR removed Power BI from the
platform — see `docs/adr/ADR-015-replace-powerbi-with-echarts.md`.
