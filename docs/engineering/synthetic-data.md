# Synthetic Data Standards

Bramvel is fictional. All source data is generated. This document is the contract
that makes 26 projects work on the same data.

---

## Principles

| Principle | Meaning |
|---|---|
| Deterministic | Same seed and profile produce byte-identical output, always |
| Reproducible | Never committed. Regenerated on demand from the seed |
| Parameter-driven | Every volume and rate comes from `docs/business/parameters.md` |
| Realistic | Contains the patterns analytics must find — and the defects it must handle |
| Layered | Source-system shaped, not warehouse shaped |

## Determinism

```python
MASTER_SEED = 20250101
```

Each generator derives its own seed deterministically:

```python
import hashlib


def seed_for(entity_name: str, master_seed: int = MASTER_SEED) -> int:
    digest = hashlib.sha256(f"{master_seed}:{entity_name}".encode()).digest()
    return int.from_bytes(digest[:8], "big")
```

Python's built-in `hash()` is not used — it is randomised per process
(`PYTHONHASHSEED`) for strings and would not reproduce byte-identical output
across runs. `hashlib.sha256` is stable across processes, machines and Python
versions. Changing the master seed regenerates everything and invalidates
every downstream artefact — treat it as a breaking change requiring an ADR.

## Generation order

Dependencies force this sequence:

```text
1  geography, currency, exchange_rate, date
2  supplier, product, store, warehouse, department
3  employee
4  customer
5  purchase_order → purchase_order_line → goods_receipt
6  inventory_position (opening)
7  sales_transaction → sales_line
8  inventory_movement → inventory_snapshot
9  return
10 shipment
11 gl_entry, ap_invoice
12 service_case
```

Each stage writes Parquet to `bramvel_platform/data/raw/<entity>/`.

## Realism requirements

Data must contain the phenomena the projects exist to analyse. Without these, the
analytics are meaningless.

| Pattern | Implementation |
|---|---|
| Weekly seasonality | Saturday peak ≈ 1.9× Tuesday trough |
| Annual seasonality | December +38%, August −12% (Southern Europe holiday effect) |
| Trend | +6.2% revenue per year, compounding |
| Channel shift | E-commerce share 11% (2021) → 18% (2025) |
| Promotions | ~14% of lines discounted; uplift 1.4×–3.2× by category |
| Price changes | Base price changes 2–4× per SKU per year |
| Product lifecycle | ~8% of SKUs launched and ~7% delisted per year |
| Customer behaviour | Pareto: top 20% of customers = 58% of identified revenue |
| Customer churn | ~18% of active members lapse per year |
| Stockouts | 3.1% of store SKU-days, clustered in fast movers |
| Supplier reliability | OTIF 91.4%, varying by supplier with persistent poor performers |
| Returns | 1.4% store, 6.8% e-commerce, concentrated in apparel and electronics |
| Shrinkage | 1.6% of revenue, higher in Health & Beauty |

**Inventory Turnover, Days of Inventory and Stockout Rate are a different
measurement grain than the figures above, permanently, by design.**
`inventory_snapshot` (the source of all three) is weekly grain, and scoped
to (product, location) pairs with at least one movement that week — not a
full-assortment daily snapshot (`inventory_movement.py`'s own docstring:
daily × full assortment would be ~50-70x this table's row count, for no
analytical benefit this portfolio needs). `docs/business/parameters.md`'s
`INVENTORY_TURNOVER_PER_YEAR` (9.2), `AVERAGE_DAYS_OF_INVENTORY` (39.7) and
the 3.1% Stockout figure above all describe daily, full-assortment
measurement. Computing them from this generator's weekly, activity-scoped
data will read persistently different (turnover reads high, days-of-supply
reads low, stockout rate reads low) — this is an accepted characteristic of
a single-machine-scale synthetic generator, not a calibration gap that
narrows over time. `test_calibration.py`'s three checks for these
(`test_stockout_rate_is_sane`,
`test_inventory_turnover_and_days_of_inventory_are_sane`) assert the
measurement is sane, not that it approaches the documented figures — do not
"fix" them to compare against `parameters.md` directly; that comparison is
the thing this note exists to head off.

## Deliberate defects

Real data is dirty. The generator injects defects so that EATP-006 (Data Quality)
and EATP-005 (MDM) have real work to do:

| Defect | Rate | Where |
|---|---|---|
| Duplicate customer records | 3.2% | CRM vs. e-commerce registrations |
| Missing customer identification | 38% | POS transactions |
| Inconsistent address formatting | 12% | Customer and supplier |
| Null non-critical attributes | 4% | Product descriptive fields |
| Late-arriving transactions | 0.8% | POS, 1–3 days late |
| Currency rounding differences | 0.1% | Multi-currency conversion |
| Orphan foreign keys | 0.05% | Deleted products still referenced |
| Contradictory master data | 1.1% | Same product, different category by system |

Defect rates are fixed and documented so quality metrics are reproducible and
measurable. Do not "fix" the generator to remove them.

## Known implementation gaps

Documented figures with no generator logic behind them yet, found during
EATP-001's calibration audit (`bramvel_platform/source_systems/tests/test_calibration.py`).
Not bugs in existing logic — nothing was ever built, so there's nothing
silently wrong. Left unimplemented deliberately: build each when the
project that actually needs it starts, not speculatively now.

| Gap | Documented at | Build when |
|---|---|---|
| Orphan foreign keys (0.05%) | This file, Deliberate defects | Not yet claimed by a roadmap project — EATP-005 (MDM) and EATP-006 (Data Quality), the two projects this defect would naturally exercise, both closed without it. Pick up when a project's acceptance criteria actually needs a deleted-product-still-referenced case to test against. |

### Resolved

| Gap | Built by | What |
|---|---|---|
| Promotion uplift by category (1.4×–3.2×) | EATP-017 (Demand Prediction) | `sales_transaction.py`'s `_PROMO_UPLIFT_BY_CATEGORY` multiplies a promotional line's quantity (evenly spaced 1.4x-3.2x across `parameters.CATEGORIES`' fixed order) before any amount is computed from it. Originally slated for EATP-020, moved up because EATP-017's own acceptance criteria needed a real uplift pattern to estimate against — per this section's own policy, built by the project that actually needs it. Regenerating (same seed) and a full warehouse rebuild are required; every project built before EATP-017 reports slightly different promotional-line figures as a result (methodology unaffected). |

## Source-system shape

Generated data mirrors how each system would actually store it — not the warehouse
model. That means denormalised POS receipts, ERP tables with codes rather than
names, CRM records with free-text fields, and different customer identifiers per
system. The warehouse's job is to reconcile them.

## Output contract

```text
bramvel_platform/data/raw/<entity>/<entity>_<yyyymm>.parquet
```

Every file carries `_extracted_at`, `_source_system`, `_batch_id`.

## Regenerating

```bash
uv run python -m bramvel_platform.source_systems.generate --profile dev --seed 20250101
```

Runtime at `dev` profile: approximately 4 minutes.

Changing the generator after a project has been built invalidates that project's
results. Record any change in `bramvel_platform/source_systems/CHANGELOG.md` and state which
projects need rebuilding.
