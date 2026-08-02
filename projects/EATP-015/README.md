# EATP-015 — Operational Performance Analytics

| | |
|---|---|
| Charter | `roadmap/charters/EATP-015.md` |
| Status | See `roadmap/ROADMAP.md` |
| Depends on | EATP-009, EATP-010 (both `Done`) |

## Objective

Cross-functional operational analytics spanning logistics, warehouse
throughput, store operations and customer service — perfect order rate end
to end, warehouse throughput, DC-to-store service level, customer service
volume and resolution, and the correlation between operational failures and
sales impact, at `dev` scale.

## How to run

```bash
cd ~/bramvel
uv sync

# 1. Regenerate source data -- this project added is_complete/is_undamaged
#    columns to shipment.py, so the raw shipment parquet must be regenerated
#    before the warehouse can pick them up.
uv run python -m bramvel_platform.source_systems.generate --profile dev --seed 20250101

# 2. Warehouse must already be built (EATP-001) -- this project also
#    rebuilds fact_shipment (new columns) and mart_operations.
export DBT_PROFILES_DIR=bramvel_platform/transform
export DUCKDB_PATH=bramvel_platform/warehouse/bramvel.duckdb
uv run dbt build --project-dir bramvel_platform/transform --select +fact_shipment+ marts.operations --full-refresh

# 3. Serve the dashboard (reads `core` and `mart_operations` live on every
#    request -- no export step, no second server)
uv run uvicorn app.main:app --app-dir projects/EATP-015 --port 8015
# -> http://localhost:8015
```

`uv run pytest projects/EATP-015 -q` runs this project's own tests, scoped
per `docs/governance/standards.md`'s safe invocation pattern -- never a bare
`uv run pytest` at the repo root. `uv run pytest bramvel_platform/semantic -q`
covers the two unblocked logistics metrics; `uv run pytest
bramvel_platform/source_systems -m slow -q` covers the `shipment.py`
generator change.

## What was built

### 1. A bug fixed in a shared platform file

`fact_shipment.sql` silently dropped `promised_delivery_date` even though
`stg_tms__shipment` had always staged it — the reason
`on_time_delivery_pct_logistics` and `perfect_order_rate_pct` sat
`status: blocked` in `bramvel_platform/semantic/registry/logistics.yaml`
since EATP-002/003 for no real reason. Fixed by adding
`promised_delivery_date_key` to `fact_shipment`. Full account, including why
both metrics are scoped to receiver-facing legs
(`destination_type <> 'warehouse'`) rather than the existing `leg_number = 1`
convention, in `docs/model.md`.

### 2. Two synthetic columns, genuinely missing data

Perfect Order Rate % also needs completeness and damage signals no source
system has ever produced. Added `is_complete`/`is_undamaged` to
`bramvel_platform/source_systems/entities/shipment.py` at documented
implementation-choice rates (97% / 98%), the same treatment already applied
to that file's on-time rate and failure rate. `CHANGELOG.md` entry
2026-08-02. Full rationale in `docs/model.md`.

### 3. `mart_operations`

`bramvel_platform/transform/models/marts/operations/`. Three dbt tables —
everything else resolves through the semantic layer directly:

| Table | Grain |
|---|---|
| `operations_shipment_performance_by_warehouse_month` | origin warehouse × destination type × month |
| `operations_service_case_by_type_channel_month` | case type × sales channel × month |
| `operations_perfect_order_vs_sales_by_store_month` | store × month |

### 4. Dashboard (`app/`)

FastAPI + Apache ECharts, four tabs matching the charter's report sections
(Network Performance, Service Levels, Customer Service, Incident Impact).
Every KPI the semantic layer already exposes calls
`bramvel_platform.semantic.engine.resolver.resolve()` directly (ADR-008 /
ADR-015); the warehouse×month heatmap, the store-level failure-vs-sales
scatter and the carrier transit-time breakdown read `mart_operations` /
`core` directly, per `docs/architecture/platform.md` (same precedent
EATP-009/010 set). Full architecture in `docs/model.md`.

## Results

Measured at `dev` scale profile. FY2025 = 2025-01-01 to 2025-12-31; full
history = 2021-01-01 to 2025-12-31.

| | Value |
|---|---|
| Shipments, FY2025 | 21,001 |
| On-Time Delivery % (Shipments), FY2025 | 87.09% |
| Perfect Order Rate %, FY2025 | 82.85% |
| Cost per Shipment, FY2025 | EUR 74.94 |
| DC → Store Shipments, full history | 11,507 |
| DC → Store On-Time %, full history | 86.86% |
| DC → Store Perfect Order %, full history | 82.57% |
| Cases, FY2025 | 4,856 |
| First Contact Resolution %, FY2025 | 93.50% |
| Average Resolution Time, FY2025 | 119.1 hours |
| Cases per 1,000 Transactions, FY2025 | 21.14 |
| Failed Shipments, FY2025 | 625 |
| Reopened Case %, FY2025 | 6.40% |

Sanity check: 87.09% (on-time) × 97% (complete) × 98% (undamaged) ≈ 82.8% —
matches the measured 82.85% perfect order rate almost exactly, confirming
the three conditions are being ANDed correctly rather than double-counted
or applied independently.

## Acceptance criteria — verified

- [x] **Perfect order rate requires all three conditions on the same
      delivery** — `perfect_order_rate_pct` in `logistics.yaml` ANDs
      on-time, `is_complete` and `is_undamaged` in one `COUNT(*) FILTER`
      expression, same row. Verified both by reading the SQL and by the
      arithmetic sanity check above (measured rate matches the expected
      product of the three independent pass rates).
- [x] **Failed delivery attempts appear in both numerator and denominator
      correctly** — a `FAILED` leg (`delivery_date_key IS NULL`) is excluded
      from the numerator but counted in the denominator by construction
      (625 FY2025 failed shipments included in `shipment_count` but not
      `perfect_order_count`/`on_time_count`). See `docs/model.md`'s
      Limitations section for the caveat: this generator never produces a
      separate retry row, so the "both count" rule is demonstrated only for
      the failed row itself, not a real retry pair.
- [x] **Carrier data limitations are stated where transit analysis is
      partial** — Network Performance tab's transit-by-carrier chart
      captions the two partial-tracking carriers (QuickShip Partners,
      RegionalFleet) directly, per `docs/domains/logistics.md`.
- [x] **Service case volume is flagged as understated for in-store
      contact** — Customer Service tab surfaces
      `docs/domains/customer-service.md`'s note directly under the KPI row.

## Design decisions

See `docs/model.md` for the full account: the `fact_shipment` bug, the
synthetic completeness/damage columns, the receiver-facing grain decision
for on-time/perfect-order, the `mart_operations` table design, and the
carrier transit-time limitation.

## Limitations

- **`is_complete`/`is_undamaged` are synthetic, not measured** — no source
  system captures either signal; the resulting Perfect Order Rate % is
  internally consistent but not validated against a real benchmark.
- **No retry row exists for a `FAILED` leg** in this generator — see
  `docs/model.md`.
- **Case-to-store correlation not built** — `fact_service_case` has no
  `store_key` (only ~71% transaction-linkage success); the Incident Impact
  tab's correlation view covers logistics failures vs. store sales only.

## Permanent knowledge (Phase 5)

- `docs/catalogs/kpi-catalog.md` — updated the Logistics table's notes for
  On-Time Delivery % (Shipments) and Perfect Order Rate % to state the
  receiver-facing scoping and the synthetic completeness/damage rates.
- `bramvel_platform/semantic/registry/logistics.yaml` — unblocked
  `on_time_delivery_pct_logistics` and `perfect_order_rate_pct`.
- `bramvel_platform/transform/models/core/facts/fact_shipment.sql` — added
  `promised_delivery_date_key`, `is_complete`, `is_undamaged` columns
  (additive; existing columns unchanged), plus schema/test entries in
  `_facts_finance_logistics__schema.yml`.
- `bramvel_platform/source_systems/entities/shipment.py` — added
  `is_complete`/`is_undamaged` generation; `CHANGELOG.md` entry 2026-08-02.
- `bramvel_platform/transform/dbt_project.yml` — added the
  `mart_operations` schema mapping.
- No new dimension, fact table or ADR — `promised_delivery_date_key`,
  `is_complete` and `is_undamaged` are new *columns* on an existing fact,
  not a new fact table.
