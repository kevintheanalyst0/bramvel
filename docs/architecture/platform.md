# Platform Architecture

---

## Layers

```text
┌─ 5  Consumption ──────────────────────────────────────────┐
│    Power BI · FastAPI services · AI copilots · notebooks  │
├─ 4  Semantic ─────────────────────────────────────────────┤
│    Metric definitions · governed API · NL query interface │
├─ 3  Warehouse ────────────────────────────────────────────┤
│    Conformed dimensions · fact tables · marts             │
├─ 2  Transformation ───────────────────────────────────────┤
│    dbt models · data quality tests · lineage              │
├─ 1  Ingestion ────────────────────────────────────────────┤
│    Extraction from source systems · raw landing           │
├─ 0  Sources ──────────────────────────────────────────────┤
│    ERP · POS · E-commerce · CRM · WMS · TMS · HRIS        │
└───────────────────────────────────────────────────────────┘
```

## Rules between layers

| Rule | Meaning |
|---|---|
| No layer skipping | Consumption never reads raw. BI never reads sources directly. |
| One direction | Data flows up only. No layer writes downward. |
| Semantic owns metrics | A dashboard never re-implements a formula. It calls the semantic layer. |
| Warehouse owns grain | Grain is declared once, in the fact table, and never changed silently. |

## Warehouse zones

| Zone | Schema | Contains | Loaded by |
|---|---|---|---|
| Raw | `raw` | Source extracts, untransformed, append-only | Ingestion |
| Staging | `stg` | Typed, renamed, deduplicated. One model per source table | dbt |
| Core | `core` | Conformed dimensions and fact tables. The single source of truth | dbt |
| Marts | `mart_<domain>` | Domain-specific aggregates and wide tables for BI | dbt |

Consumers read `core` and `mart_*` only. Never `raw` or `stg`.

## Ownership

| Layer | Owning project |
|---|---|
| Sources | Platform foundation (`bramvel_platform/source_systems/`) |
| Ingestion, Transformation, Warehouse | EATP-001 |
| Semantic | EATP-002 |
| Consumption — BI | EATP-008 to EATP-015 |
| Consumption — models | EATP-016 to EATP-021 |
| Consumption — AI | EATP-022 to EATP-026 |

Governance projects (EATP-003 to EATP-007) cut across all layers.
