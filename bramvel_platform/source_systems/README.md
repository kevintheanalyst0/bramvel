# Source Systems Generator — EATP-000

Generates the seven simulated source systems. Prerequisite for every other project.

Standards: `docs/engineering/synthetic-data.md`. Figures: `docs/business/parameters.md`.

## Status

Done. All 12 stages / 21 entities implemented and generating end to end at
every scale profile. See `roadmap/ROADMAP.md` for the formal status entry.

## Scope

| System | Generates |
|---|---|
| ERP | Product master, vendor master, purchase orders, invoices, general ledger |
| POS | Store transactions and lines |
| E-commerce | Orders, lines, web sessions |
| CRM | Customers, loyalty, campaigns, service cases |
| WMS | Stock positions, movements, receipts |
| TMS | Shipments, routes, carriers |
| HRIS | Employees, positions, payroll, absence |

## Contract

Output: `bramvel_platform/data/raw/<entity>/<entity>_<yyyymm>.parquet`

Ground truth for MDM evaluation (EATP-005): `bramvel_platform/data/raw/_ground_truth/`.
Covers the two injected defects with a well-defined correct answer — duplicate
customer records and contradictory product master data. Supplier deduplication
has no ground truth; it is evaluated empirically in EATP-005.

```bash
uv run python -m bramvel_platform.source_systems.generate --profile dev --seed 20250101
```

Deterministic. The same profile and seed always produce byte-identical output.

## Rules

- Every volume and rate comes from `docs/business/parameters.md`. Nothing is hardcoded.
- Data is shaped like the source system would store it, not like the warehouse wants it.
- Deliberate defects are documented and must not be "fixed".
- Any change is recorded in `CHANGELOG.md` with the projects it invalidates.
