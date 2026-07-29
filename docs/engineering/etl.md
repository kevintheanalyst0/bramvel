# ETL and Transformation Standards

---

## Pattern

Extract → Load → Transform. Raw data lands untransformed; all logic lives in dbt.

| Stage | Tool | Writes to |
|---|---|---|
| Extract | Python, `bramvel_platform/lib/extract/` | Parquet in `bramvel_platform/data/raw/` |
| Load | dbt sources / DuckDB external tables | `raw` schema |
| Transform | dbt | `stg` → `core` → `mart_*` |

Reason: raw stays reproducible and auditable; transformation stays testable and
version-controlled in SQL.

## Layer rules

### `raw`

- Exact copy of the source. No renaming, no casting, no filtering.
- Append-only. Never updated, never deleted.
- Every row carries `_extracted_at`, `_source_system`, `_batch_id`.

### `stg`

One model per source table. Allowed operations, and nothing else:

- Rename columns to conventions
- Cast types
- Deduplicate on the natural key
- Handle NULLs
- Basic value cleaning (trim, case)

No joins. No business logic. No aggregation.

### `core`

- Conformed dimensions and fact tables.
- All business logic lives here.
- Grain declared in a comment at the top of every model.
- Every fact joins only to conformed dimensions.

### `mart_*`

- Aggregates and wide tables shaped for consumption.
- Read from `core` only.
- May be materialised as tables for performance.

## Materialisation

| Layer | Strategy |
|---|---|
| `stg` | View |
| `core` dimensions | Table, full refresh (small) |
| `core` facts | Incremental on `date_key` |
| `mart_*` | Table |

## Incremental loads

Facts load incrementally on `date_key`, with a lookback window to catch late data:

```sql
{{ config(materialized='incremental', unique_key='sales_line_key',
          incremental_strategy='delete+insert') }}

{% if is_incremental() %}
  WHERE date_key >= (SELECT MAX(date_key) - 7 FROM {{ this }})
{% endif %}
```

Lookback default: 7 days. Longer if the source justifies it, documented in the model.

## Idempotency

Every pipeline must be safe to re-run. Running twice produces the same result as
running once. No pipeline appends without a deduplication key.

## Error handling

| Situation | Action |
|---|---|
| Source unavailable | Fail fast, log, do not partially load |
| Row fails validation | Route to `raw.rejected_rows` with the reason, continue |
| Rejected rows exceed 1% of the batch | Fail the run |
| Referential integrity miss | Assign the Unknown member (`-1`), log, continue |

## Logging

Every run records: `batch_id`, model, start time, duration, rows in, rows out,
rows rejected. Written to `core.etl_run_log`.

## Documentation

Every dbt model carries a `schema.yml` entry with a description for the model and
for every column. A model without documentation fails review.
