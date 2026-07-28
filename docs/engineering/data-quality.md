# Data Quality Standards

Tests are dbt tests. No separate framework.

---

## Dimensions and thresholds

| Dimension | Measured by | Threshold | On breach |
|---|---|---|---|
| Completeness | % non-null on required columns | ≥ 99.5% | Warn below, fail below 98% |
| Uniqueness | Duplicate rate on the natural key | 0% | Fail |
| Validity | % passing format and range rules | ≥ 99.9% | Fail |
| Referential integrity | % of FKs resolving to a real member | 100% | Fail |
| Consistency | Cross-table reconciliation variance | ≤ 0.1% | Fail |
| Timeliness | Hours since last successful load | ≤ 26 h | Warn |
| Accuracy | Variance vs. source control total | ≤ 0.01% | Fail |

`raw.rejected_rows` never exceeds 1% of a batch.

## Mandatory tests

Every dimension:

```yaml
- unique and not_null on the surrogate key
- unique on (natural key, valid_from) for Type 2
- accepted_values on every status or type column
- exactly one row with is_current = true per natural key
```

Every fact:

```yaml
- not_null on every foreign key
- relationships test on every foreign key
- unique on the fact surrogate key
- accepted_range on every quantity and amount
- row count within ±20% of the previous load
```

## Severity

| Severity | Meaning | Effect |
|---|---|---|
| `error` | Data is wrong | Build fails, nothing is published |
| `warn` | Data is suspicious | Build continues, logged and reported |

Default is `error`. Downgrading a test to `warn` requires a comment explaining why.

## Reconciliation

After every load, compare against the source control totals:

| Check | Tolerance |
|---|---|
| Row count, source vs. `raw` | Exact |
| Sum of `net_sales_amount`, `stg` vs. `core` | ≤ EUR 0.01 |
| Sum of `net_sales_amount`, `core` vs. `mart` | ≤ EUR 0.01 |

Any variance beyond tolerance stops publication.

## Issue handling

1. Detect — a test fails
2. Contain — the build stops, the previous version stays published
3. Diagnose — identify the layer where the defect entered
4. Fix at source — never patch downstream
5. Add a test that would have caught it earlier
6. Record it in `projects/EATP-006/` issue log

Fixing a symptom without adding a test is not a fix.

## Profiling

Every new source table is profiled before modelling: row count, null rate,
cardinality, min/max, and top 20 values per column. Results go in the project's
`docs/` folder.
