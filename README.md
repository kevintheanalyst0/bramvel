# Bramvel Retail Group — Enterprise Analytics Platform

The whole analytics stack of a retail company, built end to end by one person: raw source data, a warehouse, a governed semantic layer, dashboards, forecasting models and AI-written executive reports.

**[Live demo](https://kevincastilloportfolio.netlify.app/bramvel/)** · **[Case study](https://kevincastilloportfolio.netlify.app/cases/bramvel.html)**

Bramvel is a fictional omnichannel retailer (412 stores, 6 countries, EUR 8.4B revenue on paper). All data is synthetic, produced by a generator in this repo.

| | |
|---|---|
| Projects | 27, all done (see [`roadmap/ROADMAP.md`](roadmap/ROADMAP.md)) |
| Stack | Python 3.13, PostgreSQL, DuckDB, dbt, FastAPI, Docker, ECharts |
| Data | Synthetic ERP, POS, e-commerce, HR and supplier sources |

## What's inside

| Area | Projects | Examples |
|---|---|---|
| Enterprise Data Platform | 001–007, 027 | dbt warehouse, semantic layer, KPI catalog (70 governed metrics), metadata, master data, data quality, lineage, the portal that ties it together |
| Business Intelligence | 008–015 | Sales, inventory, procurement, finance, customer, HR, executive and operations dashboards |
| Advanced Analytics | 016–021 | Sales and demand forecasting, customer segmentation, inventory and pricing optimization |
| Artificial Intelligence | 022–026 | Business copilot, executive assistant, natural-language analytics, recommendations, decision support |

Every KPI is defined once, in the semantic layer, and every dashboard reads it from there, so the same number means the same thing everywhere.

## How it was run

Like a real program rather than a pile of notebooks: each project has a charter (objective, scope, definition of done), a checklist, tests and its own architecture decisions (`docs/adr/`). I used AI coding assistants for much of the implementation; the design, the data model, the KPI definitions and the review of every result are mine.

## Repository map

| Path | Contains |
|---|---|
| `docs/` | Governance, business context, architecture, domains, engineering standards, catalogs, ADRs |
| `roadmap/` | The roadmap and one charter per project |
| `projects/` | Project implementations (`EATP-001` … `EATP-027`) |
| `bramvel_platform/` | Shared code and the synthetic data generator |
| `templates/` | Document templates |

Start with `docs/business/company.md` (what Bramvel is), then `roadmap/ROADMAP.md` (what was built and in what order).

## Running it locally

Developed on Ubuntu (WSL2). Keep the repository inside the Linux filesystem (for example `~/bramvel`), not under `/mnt/c/`, for acceptable I/O performance.

```bash
uv sync
docker compose -f bramvel_platform/docker-compose.yml up -d
```

## Author

Kevin Castillo, Data & BI Analyst · [Portfolio](https://kevincastilloportfolio.netlify.app) · castillok54@gmail.com
