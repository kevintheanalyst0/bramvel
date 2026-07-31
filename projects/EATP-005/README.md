# EATP-005 — Enterprise Master Data Management

## Objective

Resolve the deliberate master data conflicts the generator injects: duplicate
customers across CRM and e-commerce, contradictory product category
attributes between ERP and POS, and duplicate suppliers. Produce golden
records with documented, tested survivorship rules, and measure match
quality against the generator's known ground truth.

## How to run

```bash
cd ~/bramvel
uv sync

# 1. Build the MDM outputs (needs the raw source-system extract — see
#    docs/engineering/synthetic-data.md if bramvel_platform/data/raw/ doesn't exist yet)
uv run python projects/EATP-005/run_pipeline.py

# 2. Score match quality against the generator's ground truth
uv run python projects/EATP-005/measure_quality.py

# 3. Build the warehouse's mdm and dependent dim/fact models
uv run dbt build --project-dir bramvel_platform/transform --profiles-dir bramvel_platform/transform \
  --select mdm dim_customer dim_supplier fact_sales_line fact_return_line fact_service_case fact_shipment
```

`uv run pytest projects/EATP-005/tests -q` runs entirely against small
in-memory fixtures — no raw data or warehouse required.

## Results

Measured against the `dev`-profile source extract's latest monthly batch
(`bramvel_platform/data/raw/`) and the generator's ground truth
(`bramvel_platform/data/raw/_ground_truth/`):

**Customer matching** — 15,480 customers evaluated, 802 matched pairs found
(2 independent deterministic signals plus the probabilistic pass), 480
duplicate clusters resolved to a golden record:

- **Precision 1.0, recall 1.0** against the ground truth's 480 true duplicate
  pairs — 0 false positives, 0 false negatives.
- **Duplicate rate: 3.1% baseline → 0.0% residual.** Baseline is every
  customer_id the ground truth records as a duplicate registration, as a
  share of the current customer base (matches `docs/domains/customer.md`'s
  documented 3.2% injection rate within sampling noise). Residual is the
  share whose duplicate was never resolved to its true golden id.
- Two deterministic signals (phone, email) plus one probabilistic signal
  (name + address, blocked by country and surname initial) together account
  for all 480 true duplicates in this dataset — the probabilistic pass exists
  as the documented safety net for duplicates that share neither a clean
  phone nor a recoverable email, per the charter's scope, even though this
  run's duplicates all happened to carry at least one deterministic signal.

**Product attribute resolution** — 67,787 SKUs in the current assortment,
793 with an ERP/POS category conflict (1.2%, consistent with
`docs/engineering/synthetic-data.md`'s documented 1.1% "contradictory master
data" rate): **100% resolved** (793/793) — ERP always wins, computed
directly in SQL (`mdm_product_attribute_resolution.sql`).

**Supplier deduplication** — 2,840 suppliers evaluated, 0 pairs found.
Expected: `bramvel_platform/source_systems/entities/supplier.py` draws every
`supplier_name` from `Faker.unique.company()`, so no duplicate-supplier
defect exists to find at the generator's current behaviour. The matching
engine, crosswalk and survivorship rule are built and unit-tested to the
same standard as customer matching regardless (per the charter's scope), and
will start producing real merges the day the generator injects a
duplicate-supplier defect.

Full numbers: `outputs/pipeline_summary.json` (build) and
`outputs/measurement_summary.json` (quality).

## Acceptance criteria — verified

- [x] **Duplicate customer rate reduced from 3.2% to under 0.3%** — observed
  baseline 3.1%, residual 0.0% after MDM.
- [x] **Precision above 0.98 and recall above 0.90** — 1.0 / 1.0 against the
  generator's ground truth.
- [x] **Every survivorship decision is explainable** — `mdm_customer_crosswalk`
  and `mdm_supplier_crosswalk` record `match_method`, `matched_on` and
  `match_confidence` for every touched record; `mdm_customer_golden_attribute`
  records which rule (`resolve_marketing_consent`) produced each override;
  `mdm_product_attribute_resolution` records `winning_source` for every SKU.
- [x] **Product attribute contradictions resolved for over 95% of affected
  SKUs** — 100% (793/793 conflicts in the current assortment).
- [x] **No customer is merged without an audit record** — `mdm_customer_crosswalk`
  is the audit trail itself: a customer_id absent from it was never merged;
  every merged customer_id has a row.

## Design decisions

- **Two deterministic passes plus one blocked probabilistic pass for
  customers.** Phone and email are independent signals on the generator's
  actual defect (CRM vs. e-commerce registrations sharing phone/address/name
  with a deliberately "messy" email); probabilistic name+address matching,
  blocked by country and surname initial, is the required safety net per the
  charter's scope. See `src/matching/customer_matching.py`'s docstring and
  `ADR-013` for the `rapidfuzz` decision.
- **Union-find clustering, earliest-registered member wins.** A customer
  matched by more than one signal still resolves to a single golden record;
  the golden id is the earliest `registration_date` (ties broken on
  `customer_id`, which is assigned sequentially at creation).
- **ERP always wins for product category — no record-linkage needed.**
  Unlike customer/supplier, there is exactly one row per `product_id`, never
  a duplicate to link, so resolution is a straight column comparison
  computed directly in SQL (`mdm_product_attribute_resolution.sql`), not a
  Python matching stage.
- **Golden supplier is the higher-OTIF cluster member** — reliability is the
  signal that plays the role CRM plays for customers and ERP plays for
  product category.
- **Deduplication happens at the warehouse boundary, not in the source
  data.** `dim_customer.sql` and `dim_supplier.sql` exclude every
  non-canonical duplicate via `mdm_customer_crosswalk` /
  `mdm_supplier_crosswalk`; `fact_sales_line`, `fact_return_line`,
  `fact_service_case` and `fact_shipment` resolve `customer_id` through the
  crosswalk to the golden id before joining `dim_customer`, so a fact row
  recorded under a duplicate registration still attributes to the right
  customer instead of falling back to -1 Unknown.

## Limitations

- **Supplier deduplication is unexercised against real data.** The engine,
  crosswalk and `resolve_supplier_address` survivorship rule are built and
  unit-tested, but the generator injects no duplicate-supplier defect today
  — see `src/matching/supplier_matching.py`'s docstring.
- **Precision/recall are measured on one dataset instance.** The generator
  is deterministic (`docs/engineering/synthetic-data.md`), so these figures
  are reproducible for the same seed and profile, not a statistical
  estimate across many random draws.
- **The probabilistic pass's contribution is untested at the margin in this
  dataset.** Every true duplicate in the current data carries a
  deterministic signal (shared phone or recoverable email), so this run
  doesn't exercise a case resolved by name/address similarity alone — the
  probabilistic thresholds are validated by `tests/test_customer_matching.py`
  instead, on synthetic pairs that share neither.
