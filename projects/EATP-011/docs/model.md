# EATP-011 — Model notes

Detailed account of the two shared-generator bugs, the mart's allocation
logic, and the dashboard architecture. `README.md` has the summary and
results table; this file has the walkthrough.

## Bug 1 — e-commerce revenue posted without currency conversion

`gl_entry.py`'s revenue/COGS/tax block groups sales by `(_post_store,
transaction_date)`, where `_post_store` is the real `store_id` for in-store
sales but a single shared pseudo-store (`"ECOM"`) for every e-commerce
transaction, regardless of the customer's actual country. The currency for
each group was then resolved as:

```python
country = store_country.get(row["_post_store"])       # None for "ECOM"
currency = currency_by_country.get(country, "EUR")     # defaults to EUR
```

Real store IDs resolve correctly (a store's country never changes). But
`"ECOM"` is not in `store_country`, so every e-commerce group silently
defaulted to EUR — even though a Mexican, Colombian or Chilean e-commerce
customer's raw `net_amount` is genuinely denominated in MXN/COP/CLP
(`sales_transaction.py` prices every line, in-store or online, from the
customer's own country). COP and CLP have very small unit value (≈0.0002 and
≈0.001 EUR respectively), so posting their raw face value as if it were
already EUR inflated revenue by roughly that factor for those transactions.

**Sample, January 2021** (found via `sales_line_batches`/
`sales_transaction_batches` for that month, grouped by `channel ==
'ecommerce'` and `currency_code`):

| Currency | Raw local net_amount (e-commerce, Jan 2021) | Correct EUR (× rate_to_eur ≈ 0.00020651 for COP) |
|---|---|---|
| COP | 41,431,000 | ≈ €8,558 |
| CLP | 8,206,700 | ≈ €7,801 (rate ≈ 0.00095) |
| MXN | 144,995 | ≈ €6,834 (rate ≈ 0.0471) |
| EUR | 25,281 | €25,281 (no conversion needed) |

Pre-fix, the COP/CLP/MXN rows posted at their raw face value (49.8M
"EUR") instead of ≈€23.2K — a ~2,150x overstatement for that one month's
non-EUR e-commerce alone, and the dominant contributor to GL revenue running
~150x too high overall at `dev` scale (5-year total: €5.53B posted vs.
€36.9M real net sales).

**Fix**: group and convert by the transaction's own `currency_code`
(already present on `sales_transaction_batches`) instead of deriving
currency from `_post_store`. Real in-store groups are unaffected (same
currency either way); e-commerce groups now convert correctly per
transaction. Verified post-fix: GL revenue (`account_type = 'REVENUE'`,
`currency_code = 'EUR'` — no FX ambiguity) for FY2025 = €8,278,619.03 vs.
`fact_sales_line`'s €8,278,614.80 — €4.23 apart on €8.28M.

## Bug 2 — payroll/OPEX generated at full scale, revenue at profile scale

`docs/business/parameters.md`'s scaling rule: fact rows and customers scale
down by the profile factor (`dev` = 0.001); every other dimension —
including the 31,400-employee headcount — stays at full cardinality "to
keep dimensional analysis realistic." `gl_entry.py`'s payroll and flat-opex
postings used that real, unscaled headcount and real salaries directly:

```python
payroll_by_dept = (
    employee_snapshots[month].group_by("department_id")
    .agg((pl.col("base_salary_eur").sum() / 12).round(2).alias("_amount"))
)
```

This is correct and necessary for HR-domain realism (EATP-013's future
headcount analysis needs real employee counts), but it means payroll/opex
dollar *throughput* comes out at full company scale (~€0.88M/year,
independent of profile) while revenue — built from the scaled
`fact_sales_line`/`fact_sales_transaction` — comes out at `dev` scale
(~€7-8M/year full company, i.e. ~1000x smaller than the real €8.4B
narrative). Comparing a full-scale cost to a `dev`-scale revenue gave an
EBITDA margin around **-55%** the first time this was measured end-to-end
(gross profit ≈€1.37M against opex ≈€4.42M, 5-year cumulative at the
original, unscaled rate).

**Fix, part A — scale-invariance.** `generate()` now takes `profile_factor`
and multiplies the *posted amount* (not headcount/warehouse row counts) of
payroll, flat opex and depreciation by it before writing the journal entry.
Headcount/warehouse dimension cardinality is untouched — only the dollar
throughput posted to the ledger scales with the profile, matching revenue.

**Fix, part B — calibrating the flat-opex rate.** Even with scale-invariance
restored, the *ratio* of OPEX to revenue still needs to land on 6.9% EBITDA
margin. Payroll is a real, generated figure (`employee.py`'s
`base_salary_eur`) — not adjusted. The flat "Operating Expenses" account
(rent, marketing, admin, etc. — a single lumped implementation choice, "no
documented figure behind them" per this file's original header comment) is
solved algebraically:

```
target_annual_opex  = FY2025 gross profit - FY2025 net sales × EBITDA_MARGIN
target_flat_opex    = target_annual_opex - FY2025 payroll
opex_per_employee    = target_flat_opex / EMPLOYEES / 12
```

The FY2025 gross profit and net sales used here are **not** the flat
`GROSS_MARGIN` parameter (24.8%) — they are computed the same way
`fact_sales_line.sql` computes them (`net = gross - discount`, converted at
the transaction's own `rate_to_eur`; `cost = quantity × average standard
cost per product`, from `stg_wms__inventory_position`). This distinction
matters: this generator's actual per-product cost simulation produces a
gross margin that *drifts* across the 5-year history —

| Year | Gross margin (`fact_sales_line`, full history) |
|---|---|
| 2021 | 22.9% |
| 2022 | 23.7% |
| 2023 | 24.7% |
| 2024 | 25.6% |
| 2025 | 27.0% |

— and only the **5-year blended** figure (24.93%) actually lands near the
documented 24.8%; no single year does. Calibrating against the flat 24.8%
parameter for FY2025 specifically (which is what `docs/business/
parameters.md`'s "Commercial performance (FY2025)" figures describe)
produced an EBITDA margin of 8.75%, not 6.9% — the wrong margin assumption
for the year that matters, by roughly the same 2.2-point gap the table
above shows. Calibrating against the real, generator-produced FY2025 margin
(27.0%) instead closed that gap: measured EBITDA margin is 6.75%, 0.15
points off target.

This also required keeping `inventory_position` alive through stage 11 in
`generate.py` (previously dropped after stage 8 for peak-memory reasons —
see that file's own docstring) so `gl_entry.generate()` can compute real
per-product cost. A modest, bounded extension of one DataFrame's lifetime
by three stages, not the kind of duplicate-full-pipeline blowup that
docstring warns about.

**Why calibrate to FY2025 and not the full 5-year blend?** The flat opex
rate is one constant, applied to every month of history — it cannot track
both a growing revenue base (6.2%/year) and a drifting margin
simultaneously and hit 6.9% in every year at once. FY2025 is the
`CURRENT_FY_START`/`CURRENT_FY_END` convention every other EATP-0XX
dashboard already uses for its current-period KPI cards, and the year the
6.9%/24.8%/€8.40B parameters explicitly describe. Earlier years running a
richer margin than 2025 (2021 is close to break-even, in fact) is a
realistic operating-leverage artifact of fixing the calibration this way,
not a new defect.

## `finance_pnl_by_department_month` — allocation logic

Revenue and COGS live on `fact_sales_line` (`store_key`), never on
`fact_gl_entry` (whose revenue/COGS postings always carry `department_key =
-2`, since `gl_entry.py` posts them by store/day, not department). Two
allocation problems had to be solved to get a store's revenue onto the
correct department row:

1. **Multiple departments share one `(country_code, store_format)` pair.**
   `department.py` builds Store Operations departments by splitting 86
   headcount slots across 18 country×format pairs — 4-5 separate named
   departments per pair (e.g. five separate "Store Operations — ES market
   (n)" departments), not one department per pair. Joining a store directly
   to `dim_department` on `(country_code, store_format)` fans out: every
   sale gets counted once per department sharing its pair (up to 5x).
   Fixed by dividing the fanned-out per-department sum by the pair's
   department count — since department.py assigns no other basis for
   splitting a pair's stores across its departments, an equal split is the
   only allocation the source data supports.
2. **E-commerce has no country or format to match on.** `dim_store`'s -2
   ("Not Applicable") special member — the row e-commerce sales key to —
   has `country_code`/`store_format` both null, so it (correctly) matches no
   Store Operations department. Rather than silently dropping ~15-18% of
   revenue (e-commerce's documented share of the business), unmatched rows
   are bucketed onto `department_key = -2` (Not Applicable) in the mart —
   the same special member `fact_gl_entry`'s own revenue postings already
   use for "does not belong to a department."

Verified post-fix: `SUM(revenue_eur)` across every department in the mart
for FY2025 = €8,278,614.80, matching `fact_sales_line` exactly.

OPEX (payroll + the flat account, both `account_type = 'OPEX'`) posts by
`department_id` already and rolls up directly — no allocation needed.
Depreciation is excluded from this mart entirely: it posts by
`warehouse_id` only (no per-department fixed-asset model exists), and
EBITDA excludes it by definition regardless
(`docs/catalogs/kpi-catalog.md`), so there is no P&L line here that would
use it.

## Why only two mart tables

Every KPI the semantic layer already resolves (Revenue, Gross Margin %,
Operating Expenses, EBITDA, EBITDA Margin %, Days Payable Outstanding) is
called through `resolve()` directly from the app — no mart needed for
those. The two tables built here cover exactly what the resolver's
single-grouped-aggregate-query shape cannot produce: EBITDA broken out by
department/country (computed.py's `ebitda()`/`ebitda_margin_pct()`
deliberately ignore requested dimensions — EBITDA is defined as a period
metric in the catalog, not a per-department or per-country one), and the
payables aging breakdown (open/overdue/paid, which needs a `due_date`
comparison the resolver has no generic support for).
