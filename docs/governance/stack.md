# Technology Stack

The only authoritative list of approved technologies. `docs/adr/` records why.

---

## Core

| Layer | Technology | Version | Notes |
|---|---|---|---|
| Language | Python | 3.13 | |
| Package manager | uv | latest | Also manages the Python version |
| Lint & format | Ruff | latest | Replaces black, isort, flake8 |
| Testing | pytest | latest | |
| Analytical engine | DuckDB | 1.x | Default for development and analytics |
| Operational database | PostgreSQL | 16 | Simulated source systems + serving layer |
| Transformation | dbt-core | 1.x | With `dbt-duckdb` and `dbt-postgres` adapters |
| Containers | Docker + Compose | latest | Postgres and supporting services only |
| Version control | Git + GitHub | | |
| CI | GitHub Actions | | Lint and test on push |

## Analytics and applications

| Purpose | Technology | Notes |
|---|---|---|
| Dashboards | Apache ECharts (JS, via CDN) | FastAPI-served HTML, same pattern as the platform's catalog and quality apps |
| Floating elements (tooltips, popovers, dropdowns) | Floating UI (`@floating-ui/core` + `@floating-ui/dom`, JS, via CDN -- both UMD builds required, `dom` reads `core` off the global scope rather than bundling it) | Platform home only so far, pinned `1.8.0`. Wired in: project-objective tooltips on cockpit list rows. See ADR-018 |
| Motion / micro-interactions | Motion (JS, via CDN) | Platform home only so far, pinned `13.0.0`. Wired in: first-load stagger reveal only, deliberately not on hash navigation (see index.html's own comment on why). See ADR-018 |
| Typeface | Inter, self-hosted variable woff2 | `platform/design/static/fonts/`. Wired into `tokens.css` (shared -- see ADR-018's Consequences). See ADR-018 |
| Icons | Lucide (JS, via CDN) | Platform home only so far, pinned `1.29.0`, replaces the prior plain-glyph convention. See ADR-019 |
| Ad-hoc visualisation | Plotly / matplotlib | Inside notebooks and reports |
| APIs and services | FastAPI | Semantic layer, AI services |
| Visual verification | Playwright (Python) | Headless-Chromium screenshot capture for methodology.md's Phase 4 visual verification step. See ADR-012. |
| SQL parsing | sqlglot | Column-level lineage parsing from compiled dbt SQL (EATP-007). See ADR-014. |
| ML | scikit-learn | Default for tabular problems |
| Statistics | scipy | Standard-normal quantiles (service-level z-scores, EATP-019). Already present as a scikit-learn/statsmodels dependency; EATP-019 is the first project to import it directly, so it is now a direct `pyproject.toml` dependency too |
| Forecasting | statsmodels, Prophet | Time series |
| Gradient boosting | LightGBM | When linear models are insufficient |
| LLM | Anthropic API, optional at runtime | Demo mode (pre-authored scenario library) is the default; live calls only when ANTHROPIC_API_KEY is configured. Prefer Haiku; use Sonnet only where task complexity requires it. |
| Orchestration | Prefect | Introduced only when a project needs scheduling |

## Synthetic data generation (EATP-000 only)

| Purpose | Technology | Notes |
|---|---|---|
| Statistical sampling | numpy | Seeded `numpy.random.Generator`. See ADR-010 |
| Realistic free text | Faker | Names, addresses. See ADR-010 |

## Master data management and lineage (EATP-005, EATP-007 only)

| Purpose | Technology | Notes |
|---|---|---|
| Probabilistic string matching | rapidfuzz | Fuzzy name/address matching. See ADR-013 |
| Column-level lineage | sqlglot | Parses compiled dbt SQL. See ADR-014 |

## Explicitly not standard

| Technology | Reason |
|---|---|
| Tableau | ECharts is the platform's single charting engine. One tool only. |
| Airflow | Too heavy for a single-machine platform. Prefect if needed. |
| Spark | Data volumes do not justify it. See `docs/business/parameters.md`. |
| Snowflake / BigQuery | Cost. DuckDB covers the analytical workload. |
| Pandas as a pipeline engine | Use SQL and dbt for transformation. Pandas for analysis only. |

## Changing the stack

Adding or removing a technology requires an ADR. Update this file and
`docs/adr/INDEX.md` in the same commit.
