# EATP-008 — Presentation layer

Per `docs/adr/ADR-015-replace-powerbi-with-echarts.md`: FastAPI + Apache
ECharts, verified with the same Playwright screenshot step as
EATP-003/004/006/007. This is the real, final deliverable — not an
approximation of one.

## Grain and tables (unchanged)

`mart_sales` (`bramvel_platform/transform/models/marts/sales/`) was **not
rebuilt** for this change — its two dbt tables, tests and reconciliation
remain exactly as EATP-008 originally built and tested them:

| Table | Grain | Built from |
|---|---|---|
| `sales_daily_by_store_product_channel` | day, store, product, sales channel, promotion flag | `core.fact_sales_line` |
| `sales_daily_by_store_channel` | day, store, sales channel | `core.fact_sales_transaction` |

The presentation layer below does not read either table, though — see
"Where the numbers come from."

## Where the numbers come from

Every number in `app/` comes from
`bramvel_platform.semantic.engine.resolver.resolve()` — the exact function
`bramvel_platform.semantic.api.app`'s `POST /query` calls. `app/main.py`
imports it directly (in-process, same warehouse connection, no second HTTP
hop) rather than reimplementing any formula. This app is "just another
consumer" of the semantic layer, per
`docs/adr/ADR-008-the-semantic-layer-owns-metric-definitions.md`.

It does not read `mart_sales` at all: the semantic layer resolves every
metric from `core` directly, independently of the mart, and both were
already proven to reconcile to the cent (the mart's own dbt tests, still
passing, still untouched). There is nothing the mart has that the semantic
layer doesn't already provide correctly at the grain each page needs.

| Page | Metric(s) called | Dimensions |
|---|---|---|
| Executive Summary | `net_sales`, `gross_margin_pct`, `transactions`, `average_ticket`, `units_sold`, `sales_growth_pct`, `like_for_like_sales_pct` | none (FY2025 totals) / `date.year`, `date.month` (trend) |
| Product Performance | `net_sales`, `gross_margin_pct` | `product.category` |
| Store Performance | `net_sales` | `store.country_code`, `store.store_format` |
| Channel | `net_sales` | `sales_channel.channel_name` |
| Promotions | `gross_sales`, `discount`, `net_sales`, `promotional_sales_share_pct` | none, plus two filtered calls (`promotion_key = -1` / `-2`) for the promotional/base split |

`sales_growth_pct` and `like_for_like_sales_pct` are the semantic layer's
`computed`-type metrics (`bramvel_platform/semantic/engine/computed.py`) —
Python functions for logic that doesn't reduce to a single grouped
aggregate (a period-over-period self-join, in both cases).

### Like-for-Like, presented

`like_for_like_sales_pct` resolves **per eligible store** (the engine
always groups by `store.store_key`, per its own implementation), not as one
blended figure across the estate. The Executive Summary card shows the
simple average of those per-store ratios, labelled "avg. across N eligible
stores" — using only the numbers the semantic layer itself computed, not a
re-derivation. `docs/catalogs/kpi-catalog.md`'s rule (stores must have
≥365 days trading at period start) is applied by the engine; the
format-change half of the rule is a documented no-op against this synthetic
warehouse (`dim_store` has no format-change history — see EATP-001's own
Limitations).

### Period-to-date

`docs/business/parameters.md`: history ends 2025-12-31, the dataset's own
"current date for analysis." The Executive Summary's FY2025 figures
(`period_start=2025-01-01`, `period_end=2025-12-31`) are that period's
year-to-date reading as of this dataset's last real day — there is no
"today" beyond it to demonstrate a partial-year period-to-date against
without inventing one.

## Architecture

```
app/main.py           FastAPI app. Five /api/* endpoints, one per report
                       page, each a thin wrapper around resolve().
app/static/index.html Single-page shell, five tabs. Apache ECharts (CDN),
                       theme registered from platform/design/echarts-theme.js
                       before any chart renders (design-system.md).
```

No database, no export step, no Parquet, no second server. `uv run uvicorn
app.main:app --app-dir projects/EATP-008` is the entire "build."

### Concurrency note

FastAPI runs each sync `def` endpoint in its own threadpool thread. The
five tab endpoints fire concurrently on page load
(`Promise.all` in `index.html`), and a `DuckDBPyConnection` is not safe to
`execute()` from multiple threads at once — `main.py`'s `_resolve()` calls
`_state["con"].cursor()` per request rather than sharing the raw connection,
which is what actually broke (a corrupted `zip()` of columns from one
query against rows from another) before this fix. See
`tests/test_app.py::test_concurrent_requests_do_not_corrupt_shared_connection`.

### The map (Store Performance)

`docs/governance/visualization-guide.md` names "geographic map" for this
project. ECharts ships no map data of its own since v5 — the world
GeoJSON is fetched at runtime from a pinned CDN URL
(`cdn.jsdelivr.net/gh/apache/echarts@5.5.0/...world.json`), the same
"loaded via CDN" pattern `docs/governance/stack.md` already accepts for
ECharts itself. Country net sales are matched to GeoJSON features by
English country name (`ES` → `"Spain"`, etc.) for the six countries
`docs/business/parameters.md` defines.

## Verification (Phase 4)

Measured against the running app, `dev` scale profile:

- **Page load: 1.95s** (`page.goto(..., wait_until="networkidle")`,
  measured with Playwright — not estimated). Charter acceptance criterion is
  under 5 seconds.
- **Zero browser console errors** across all five tabs.
- `docs/screenshots/dashboard.png` (Executive Summary) is the charter's
  required screenshot; `product.png`, `store.png`, `channel.png`,
  `promotions.png` cover the remaining four tabs.
- Checked against `docs/governance/design-system.md`: white canvas, the one
  accent colour on every interactive/data element, module-hue sidebar dots
  only, correct "Production ready" status pill.

## Refreshing

```bash
cd ~/bramvel
export DBT_PROFILES_DIR=bramvel_platform/transform
export DUCKDB_PATH=bramvel_platform/warehouse/bramvel.duckdb
uv run dbt build --project-dir bramvel_platform/transform  # if core/mart_sales changed
uv run uvicorn app.main:app --app-dir projects/EATP-008 --port 8008
```

Nothing to export or regenerate beyond the warehouse itself — the app reads
`core` live, on every request.
