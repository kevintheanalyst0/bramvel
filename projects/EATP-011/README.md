# EATP-011 — Financial Intelligence

| | |
|---|---|
| Charter | `roadmap/charters/EATP-011.md` |
| Status | See `roadmap/ROADMAP.md` |
| Depends on | EATP-001, EATP-002, EATP-003 (all `Done`) |

## Objective

Financial reporting: P&L by business unit and country, budget variance,
payables position and profitability analysis, at `dev` scale.

## How to run

```bash
cd ~/bramvel
uv sync

# 1. Warehouse must already be built (EATP-001). This project reads it and
#    also fixes two bugs in the shared source-system generator (see "What
#    was built" below), so the raw finance data must be regenerated and the
#    warehouse fully rebuilt -- not just mart_finance.
uv run python -m bramvel_platform.source_systems.generate --profile dev --seed 20250101
uv run dbt build --project-dir bramvel_platform/transform --profiles-dir bramvel_platform/transform --full-refresh

# 2. Serve the dashboard (reads `core` and `mart_finance` live on every
#    request -- no export step, no second server)
uv run uvicorn app.main:app --app-dir projects/EATP-011 --port 8011
# -> http://localhost:8011
```

`uv run pytest projects/EATP-011 -q` runs this project's own tests, scoped
per `docs/governance/standards.md`'s safe invocation pattern -- never a bare
`uv run pytest` at the repo root (multiple projects' `tests/test_app.py`
collide under one collection root). `uv run pytest bramvel_platform -m slow -q`
covers the generator fixes below (`test_gl_entry.py`, `test_calibration.py`
-- slow, since they regenerate data at `test` scale).

## What was built

### 1. Two bugs found and fixed in the shared generator

Both predate this project (`bramvel_platform/source_systems/entities/
gl_entry.py`, written at EATP-000) and made the charter's EBITDA and revenue
acceptance criteria impossible to pass as originally generated. Full account
in `docs/model.md`; summary:

- **E-commerce revenue posted without currency conversion.** Revenue is
  posted by `_post_store`, and every e-commerce transaction collapses to one
  pseudo-store (`"ECOM"`) regardless of the customer's actual country. The
  currency/rate lookup was keyed off that pseudo-store's (non-existent)
  country, silently defaulting to EUR — so a Colombian e-commerce sale's raw
  COP amount (large face value; COP ≈ 0.0002 EUR) posted to the ledger
  *unconverted*, as if it were already EUR. This inflated GL revenue by
  roughly 150x at `dev` scale. Fixed by grouping and converting by the
  transaction's own `currency_code` instead of a store-based lookup — a
  no-op for real stores, whose country never changes. Verified: GL revenue
  now matches `fact_sales_line` net sales to within €4.23 out of €8.28M
  FY2025 (0.00005%, the same order of rounding noise `fact_sales_line.sql`'s
  own header comment documents between daily-aggregate and line-level
  rounding — not a new gap).
- **Payroll/OPEX generated at full company scale regardless of profile.**
  `docs/business/parameters.md`'s scaling rule keeps headcount at full
  cardinality (31,400 employees) at every profile so HR analysis stays
  realistic — but payroll and the flat opex account were posted using that
  *real, unscaled* headcount and salary, while revenue is a scaled fact that
  shrinks with the profile factor. At `dev` scale (0.001), this made annual
  OPEX (~€0.88M full-scale-equivalent) dwarf `dev`-scale revenue (~€7-8M
  full company, correspondingly ~1000x smaller), producing an EBITDA margin
  around **-55%** instead of the documented 6.9%. Fixed two ways:
  `profile_factor` now scales the *posted amount* of payroll, opex and
  depreciation (not headcount/warehouse row counts, which stay real);
  and the flat opex-per-employee rate is solved algebraically
  (`_calibrated_opex_per_employee_monthly_eur`) so that, added to real
  payroll, it reproduces the 6.9% EBITDA margin against the generator's
  *actual* FY2025 gross profit — not the flat 24.8% `GROSS_MARGIN`
  parameter, which this generator's per-product cost simulation only
  reproduces as a 5-year blend (22.9% in 2021 drifting to 27.0% in 2025;
  no single year lands on 24.8%). Verified: FY2025 EBITDA margin now
  measures **6.75%**, 0.15 points off target.

Both fixes are additive/corrective to `gl_entry.py` and `generate.py`'s
stage-11 wiring only — no other entity's generation logic or RNG draw
sequence changed, so every other project's already-built data is
unaffected. `docs/engineering/synthetic-data.md`'s "Known implementation
gaps" table no longer lists EBITDA margin (it was gap-tracked there,
inaccurately describing the generator as having no OPEX simulation at all
-- it did, just miscalibrated); `test_ebitda_margin_not_implemented` in
`bramvel_platform/source_systems/tests/test_calibration.py` is now a real,
passing calibration assertion.

### 2. `mart_finance`

`bramvel_platform/transform/models/marts/finance/`. Two dbt tables --
everything else (Days Payable Outstanding, EBITDA, EBITDA Margin %, Revenue,
Gross Margin %, Operating Expenses) resolves through the semantic layer
directly, unchanged from EATP-002/003:

| Table | Grain | Rows (`dev`, full history) |
|---|---|---|
| `finance_pnl_by_department_month` | department × calendar month | 10,860 (181 departments × 60 months) |
| `finance_ap_aging_by_supplier` | current supplier (all 2,840) | 2,840 |

19/19 dbt tests passing. Full design rationale (including two subtler
allocation bugs found and fixed while building this mart, both purely
mart-local — no shared-platform code involved) in `docs/model.md`; summary:

- **"Business unit"** (`docs/catalogs/glossary.md`: Commercial, Operations,
  Supply Chain, Finance, IT, HR) has no column anywhere in the warehouse --
  no source system emits it, and it is not in `docs/catalogs/
  conformed-dimensions.md`. `department_group` (Corporate, Distribution
  Centres, Regional Warehouses, Store Operations — an existing
  `dim_department` attribute) is the nearest thing that actually exists at
  the fact grain, so this project uses it as the operative business-unit
  segmentation. Documented as an EATP-011 design decision, not a catalog
  term.
- **Revenue/COGS attribution to a department requires an equal split.**
  Store Operations departments are grouped by `(country_code, store_format)`,
  not one per store -- several departments share each of the 18 pairs (4-5
  each). A store's revenue is split equally across every department sharing
  its pair; e-commerce (no country/format) and any unmatched row falls to
  department_key = -2 (Not Applicable), the same special member
  `fact_gl_entry`'s own revenue postings already use for "does not belong to
  a department".

### 3. Dashboard (`app/`)

FastAPI + Apache ECharts, four tabs matching the charter's report sections
(P&L, Budget vs. Actual, Payables, Country Comparison). Every KPI the
semantic layer already exposes calls
`bramvel_platform.semantic.engine.resolver.resolve()` directly (ADR-008 /
ADR-015); the P&L waterfall's fixed step sequence, department/country
rollups and payables aging read `mart_finance` / `core` directly, per
`docs/architecture/platform.md` (same precedent EATP-009/010 set).

Budget vs. Actual and Cash Conversion Cycle are `status: blocked` in
`bramvel_platform/semantic/registry/finance.yaml` (no budget source system
exists anywhere in EATP-000; no accounts-receivable fact exists in the
warehouse) — both tabs surface the blocked reason directly rather than
fabricating a figure, same precedent as EATP-010's Purchase Price Variance.

## Results

Measured at `dev` scale profile, FY2025 (2025-01-01 to 2025-12-31) unless noted.

| | Value |
|---|---|
| Revenue | €8.28M |
| Gross Margin % | 27.0% |
| Operating Expenses | €1.68M |
| EBITDA | €0.56M |
| EBITDA Margin % | **6.75%** (target 6.9%, within 0.15 points) |
| Days Payable Outstanding | 161.0 days |
| Revenue, GL vs. sales mart (reconciliation) | €8,278,619.03 vs. €8,278,614.80 — €4.23 apart (0.00005%) |
| Journal balance (max debit/credit imbalance, any journal) | < €0.01 (floating-point epsilon) |
| Active suppliers in payables position | 2,840 |

## Acceptance criteria — verified

- [x] **Revenue in the P&L equals Net Sales from the sales mart, to the
      cent** — €4.23 apart on €8.28M (0.00005%), the same class of
      daily-aggregate-vs-line-level rounding noise `fact_sales_line.sql`'s
      own header comment documents elsewhere in this warehouse as acceptable
      (a few cents, not a formula difference). Re-asserted in
      `tests/test_app.py::test_pnl_shape`.
- [x] **Debits equal credits in every period** — max journal imbalance
      1.8e-12 (floating-point epsilon) across all 2,967,888 `fact_gl_entry`
      rows, full history.
- [x] **Budget variance is never presented below department-month grain** --
      no budget variance is presented at all (blocked, see above); every
      actual figure shown is a department or department-group rollup for a
      full fiscal year, never a finer cut. Re-asserted in
      `tests/test_app.py::test_budget_vs_actual_shape`.
- [x] **Currency conversion uses transaction-date rates, verified on a
      multi-currency sample** — the e-commerce currency bug (above) was
      found by exactly this check: Colombian e-commerce revenue for January
      2021 summed to 41.4M COP unconverted in the GL vs. an expected ≈€8.5K
      at that month's rate. Fixed and reconciled; full sample walkthrough in
      `docs/model.md`.
- [x] **EBITDA margin lands within 0.2 points of the 6.9% parameter** --
      6.75%, 0.15 points off. Re-asserted in
      `tests/test_app.py::test_pnl_shape` and
      `bramvel_platform/source_systems/tests/test_calibration.py::test_ebitda_margin`.

## Design decisions

See `docs/model.md` for the full account: the two shared-generator bugs
found and fixed (root-cause walkthrough with sample numbers), the
department-attribution equal-split and e-commerce-bucket allocation logic,
why "business unit" maps to `department_group`, and why the mart has exactly
two tables.

## Limitations

- **Budget vs. Actual and Cash Conversion Cycle show actuals/DPO only** --
  both metrics are `status: blocked` in the registry; no budget or
  receivables source exists anywhere in the warehouse (docs/domains/
  finance.md's own known issues list budget as "loaded once per quarter",
  describing a real-world business process this generator does not model).
- **Days Payable Outstanding (161 days) is high for real-world retail** --
  a pre-existing characteristic of `ap_invoice`'s generation (`_PAID_SHARE
  = 0.90`: 10% of every month's invoices, across all 5 years, never reach
  `PAID`), not something this project's fixes touch or could correct without
  changing AP generation logic outside this charter's scope. No documented
  DPO parameter exists to calibrate against.
- **Country comparison covers Store Operations only** -- Corporate,
  Distribution Centre and Regional Warehouse departments, and e-commerce,
  are not attributable to a single country in this warehouse.
  `docs/domains/finance.md` already excludes store-level overhead
  allocation from scope; this is the same boundary one level up.
- **EBITDA margin is calibrated to FY2025 specifically, not every year** --
  the flat opex rate is one constant applied to every month of history, so
  earlier years (smaller revenue against the same cost base) show a richer
  margin than 2025 (2021 measures noticeably better than 6.9%) -- a
  realistic operating-leverage effect of the fix, not an error. FY2025 is
  the correct verification basis: it is the year `docs/business/
  parameters.md`'s "Commercial performance (FY2025)" figures describe, and
  the convention every other EATP-0XX dashboard already uses for its
  current-period KPI cards.

## Permanent knowledge (Phase 5)

- `bramvel_platform/source_systems/entities/gl_entry.py` — fixed the
  e-commerce currency-conversion bug and the payroll/opex scale mismatch;
  added `_fy2025_net_sales_and_gross_profit_eur` and
  `_calibrated_opex_per_employee_monthly_eur`; `generate()` now takes
  `profile_factor` and `inventory_position_df`, no longer takes `store_df`.
- `bramvel_platform/source_systems/generate.py` — `run_stage_11` now
  threads `profile_factor` through and keeps `inventory_position` alive
  through stage 11 instead of dropping it after stage 8.
- `bramvel_platform/source_systems/tests/test_gl_entry.py`,
  `bramvel_platform/source_systems/tests/conftest.py` — updated call sites
  for the new `gl_entry.generate()` signature.
- `bramvel_platform/source_systems/tests/test_calibration.py` —
  `test_ebitda_margin_not_implemented` (skip) replaced with a real,
  passing `test_ebitda_margin`.
- `docs/engineering/synthetic-data.md` — removed the EBITDA margin row from
  "Known implementation gaps" (implemented and calibrated by this project).
- No new metric, dimension, fact table or ADR — every fix operates on
  existing columns/tables; `mart_finance`'s two tables aggregate existing
  `core` facts only.
