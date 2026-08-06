# EATP-027 — Platform Portal

| | |
|---|---|
| Charter | `roadmap/charters/EATP-027.md` |
| Status | See `roadmap/ROADMAP.md` |
| Depends on | EATP-001 through EATP-026 (all Done) |
| Blocks | — |

## Objective

The single entry point for the whole 27-project platform: one command opens
a browser to a master dashboard of all 27 projects grouped by category, and
a dashboard per category group -- so no one has to remember 23 separate
ports again.

This is **Wave 1** of the project (see the charter's Scope). Wave 2 -- a
"Resumen" summary view added inside each of the 18 multi-tab projects, and a
small "back to portal" link on all 23 interactive projects -- is separate,
follow-on work, not built here.

## How to run

```bash
cd ~/bramvel
uv sync

# One command: rebuilds the registry, starts the portal + all 23 other
# projects' own servers, opens your browser to the portal.
uv run python projects/EATP-027/run_platform.py
# Ctrl+C stops every server it started.

# Tests (this project only)
uv run pytest projects/EATP-027 -q
```

If you only want the portal itself (without starting every other project):

```bash
uv run python projects/EATP-027/src/build_portfolio_data.py
uv run uvicorn app.main:app --app-dir projects/EATP-027 --port 8000
```

Project cards on the group pages will still try to link out to each
project's own port -- start that project's own server first (see its own
README) if you want the link to resolve.

## Architecture

```text
roadmap/ROADMAP.md + roadmap/charters/*.md
        |
   src/build_portfolio_data.py   (name, category, status, objective, port
        |                         per project -- static, never queried live)
        v
   data/portfolio.json
        |
   app/  (FastAPI: 3 static mounts, zero custom routes)
        |
   app/static/index.html  (hash-routed SPA)
        |
        +-- #/                    master dashboard: all 27, grouped
        +-- #/group/<slug>        one dashboard per category (x4)
        |        |
        |        v  (hard navigation, cross-origin -- see ADR-017)
        |   http://localhost:80XX/   each project's own, already-shipped
        |                            interface -- unchanged in Wave 1
        v
   run_platform.py  (starts the portal + all 23 child servers, opens the
                      browser, cleans up on Ctrl+C/SIGTERM)
```

`master ⟷ group` navigation runs through the View Transitions API for a
same-document cross-fade (instant fallback where unsupported); the hop out
to a project's own interface is a plain link with a short fade, since it
necessarily crosses an origin boundary (see ADR-017 for why that boundary
exists and wasn't proxied away).

## Design decisions

- **Static data, not a live query.** Every number on the master/group
  dashboards (status, objective, project count) is read once by
  `build_portfolio_data.py` from `roadmap/ROADMAP.md` and each charter, not
  queried from the warehouse at request time -- see ADR-017. This also
  means the portal's own home page never depends on any of the 23 other
  servers being healthy.
- **Port 8000 for the portal, not 8027.** Every other project follows
  `EATP-0XX → port 800XX`; the portal is the one deliberate exception,
  chosen to be the memorable "front door" address. Documented in
  `build_portfolio_data.py`, not left as a silent inconsistency.
- **Two pre-existing port bugs fixed in passing.** Building the launcher's
  port map surfaced that `EATP-007`'s own README documented port `8017`
  (colliding with EATP-017) and `EATP-003`'s README relied on uvicorn's
  default port (`8000`, now the portal's). Both READMEs are corrected to
  `8007` and `8003` respectively -- required for the launcher to start all
  24 servers without a collision, not a scope expansion.

## Future: static export (not built here)

Kevin intends to eventually publish this on his Netlify-hosted portfolio.
Netlify serves static files only -- no FastAPI process, no DuckDB
connection, no multi-process launcher. Nothing here builds that export, but
the architecture is chosen not to make it harder later: `data/portfolio.json`
is already exactly what a static host would serve, and the portal's
frontend never does anything a static host couldn't. What a future export
would still need to solve, and this project deliberately does not: a static
snapshot (or client-side-only reimplementation) of the 18 per-project
summaries (Wave 2) and of the live-compute AI projects' (022/024/026) demo
logic. That is its own future project.

## Testing

`tests/` covers `build_portfolio_data.py`'s parsing (all 27 projects found,
correct categories/ports/no-app flags -- no warehouse needed) and the
FastAPI app's static serving.
