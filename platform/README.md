# Platform

Shared infrastructure and code. Owned by no single project, used by all.

| Path | Contains |
|---|---|
| `source-systems/` | Synthetic source data generator (EATP-000) |
| `transform/` | dbt project — staging, core, marts (EATP-001 onward) |
| `semantic/` | Metric registry and query engine (EATP-002) |
| `lib/` | Shared Python package |
| `data/` | Generated data. Not versioned except seeds |
| `warehouse/` | DuckDB file. Not versioned |
| `docker-compose.yml` | PostgreSQL and pgAdmin |

Nothing here is project-specific. If code is only used by one project, it belongs in
`projects/EATP-0XX/src/`.
