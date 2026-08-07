# Architecture Decision Records

| ADR | Decision | Status |
|---|---|---|
| ADR-001 | Adopt Kimball dimensional modelling | Accepted |
| ADR-002 | Use snake_case for all identifiers | Accepted |
| ADR-003 | DuckDB as the analytical engine | Accepted |
| ADR-004 | dbt for all transformation logic | Accepted |
| ADR-005 | Fix the conformed dimension set at twelve | Accepted |
| ADR-006 | Synthetic data with documented scale profiles | Accepted |
| ADR-007 | The warehouse is the only source for analytics | Accepted |
| ADR-008 | The semantic layer owns metric definitions | Accepted |
| ADR-009 | Charter-driven context loading | Accepted |
| ADR-010 | numpy and Faker for synthetic data generation | Accepted |
| ADR-011 | Adopt a unified visual identity and per-project visualization strategy | Accepted |
| ADR-012 | Playwright for automated visual verification | Accepted |
| ADR-013 | rapidfuzz for probabilistic record matching | Accepted |
| ADR-014 | sqlglot for column-level SQL lineage | Accepted |
| ADR-015 | Replace Power BI with Apache ECharts + FastAPI for all dashboards | Accepted |
| ADR-016 | AI projects default to a pre-authored scenario library, live API optional | Accepted |
| ADR-017 | Layered platform portal, static registry, per-project ports kept | Accepted |
| ADR-018 | Motion, Floating UI and self-hosted Inter for the platform home's next visual pass | Accepted |
| ADR-019 | Lucide replaces plain-glyph icons on the platform home | Accepted |

## Rules

- One decision per record. Numbered sequentially, never renumbered.
- An accepted ADR is never edited. To change a decision, write a new ADR that
  supersedes it and set the old one to `Superseded by ADR-0XX`.
- Every ADR names what it affects, so the blast radius of a change is visible.
- Adding an ADR means updating this index and `docs/INDEX.md` in the same commit.

## Template

`templates/adr.md`
