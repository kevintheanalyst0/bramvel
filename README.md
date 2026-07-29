# Bramvel Retail Group — Enterprise Analytics Transformation Program

A complete enterprise analytics platform built as a portfolio of 26 projects for a
fictional multinational omnichannel retailer.

| | |
|---|---|
| Projects | 26, in 4 categories |
| Company | Bramvel Retail Group — 412 stores, 6 countries, EUR 8.4B revenue |
| Stack | Python 3.13, PostgreSQL, DuckDB, dbt, Power BI, FastAPI, Docker |
| Status | See `roadmap/ROADMAP.md` |

## Structure

| Path | Contains |
|---|---|
| `docs/` | Permanent knowledge: governance, business, architecture, domains, engineering, catalogs, ADRs |
| `roadmap/` | The 26 projects and their charters |
| `projects/` | Project implementations |
| `bramvel_platform/` | Shared code and the synthetic data generator |
| `templates/` | Document templates |

## Getting started

2. `docs/business/company.md` — what Bramvel is
3. `roadmap/ROADMAP.md` — what gets built and in what order

## Working on a project

```
Kevin: "Trabajemos en EATP-008"
```

The assistant reads the charter, loads only the documents it names, and follows
`docs/governance/methodology.md`. No further explanation should ever be needed.

## Environment

Developed on Ubuntu (WSL2). The repository must live inside the Linux filesystem
(`~/bramvel`), not under `/mnt/c/`, for acceptable I/O performance.

```bash
uv sync
docker compose -f bramvel_platform/docker-compose.yml up -d
```
