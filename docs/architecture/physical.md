# Physical Architecture

What actually runs, where, and how to start it. Abstractions belong in
`docs/architecture/platform.md`.

---

## Target environment

| Item | Value |
|---|---|
| Host | Windows 11 with WSL2, Ubuntu 24.04 |
| Repository location | `~/bramvel` — **must be on the Linux filesystem, not `/mnt/c/`** |
| Python | 3.13, managed by `uv` |
| Minimum resources | 16 GB RAM, 40 GB free disk |

## Services

Defined in `bramvel_platform/docker-compose.yml`.

| Service | Image | Port | Purpose |
|---|---|---|---|
| `bramvel-postgres` | `postgres:16-alpine` | 5432 | Simulated source systems, serving layer |
| `bramvel-pgadmin` | `dpage/pgadmin4` | 5050 | Optional. Database inspection |

DuckDB is not a service. It runs in-process against a file at
`bramvel_platform/warehouse/bramvel.duckdb`.

## Storage

| Path | Contains | In Git |
|---|---|---|
| `bramvel_platform/warehouse/bramvel.duckdb` | The analytical warehouse | No |
| `bramvel_platform/data/raw/` | Generated source extracts (Parquet) | No |
| `bramvel_platform/data/seeds/` | Small reference tables (CSV) | Yes |
| `projects/EATP-0XX/outputs/` | Project artefacts | Only if small and final |

Generated data is never committed. It is reproducible from a seed — see
`docs/engineering/synthetic-data.md`.

## Databases

| Database | Engine | Role |
|---|---|---|
| `bramvel_ops` | PostgreSQL | Simulated ERP, POS, CRM, WMS, TMS, HRIS, e-commerce tables |
| `bramvel_dwh` | DuckDB | `raw`, `stg`, `core`, `mart_*` schemas |
| `bramvel_serve` | PostgreSQL | Published marts for Power BI and API consumption |

Development runs entirely on DuckDB. PostgreSQL is used where a project needs a
concurrent server — the semantic layer API, the AI services, Power BI DirectQuery.

## Configuration

All connection details come from environment variables, loaded from `.env`
(gitignored). `.env.example` is committed and lists every required variable.

```text
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_USER=bramvel
POSTGRES_PASSWORD=
DUCKDB_PATH=bramvel_platform/warehouse/bramvel.duckdb
BRAMVEL_SCALE_PROFILE=dev
ANTHROPIC_API_KEY=
```

`BRAMVEL_SCALE_PROFILE` controls data volume. See `docs/business/parameters.md`.

## Startup

```bash
cd ~/bramvel
uv sync
cp .env.example .env
docker compose -f bramvel_platform/docker-compose.yml up -d
uv run python -m bramvel_platform.source_systems.generate --profile dev

export DBT_PROFILES_DIR=bramvel_platform/transform
export DUCKDB_PATH=bramvel_platform/warehouse/bramvel.duckdb
uv run dbt deps --project-dir bramvel_platform/transform
uv run dbt build --project-dir bramvel_platform/transform
```

`profiles.yml` lives inside `bramvel_platform/transform/` (not `~/.dbt/`), so
`DBT_PROFILES_DIR` must point there — dbt does not fall back to the project
directory on its own.

## CI

GitHub Actions on push to any branch:

1. `ruff format --check .`
2. `ruff check .`
3. `pytest -q`
4. Generate data at `test` profile and run `dbt build` against DuckDB

CI never touches PostgreSQL.
