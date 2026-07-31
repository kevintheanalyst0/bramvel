# ADR-015 -- Replace Power BI with Apache ECharts + FastAPI for all dashboards

| | |
|---|---|
| Status | Accepted |
| Date | 2026-07-29 |
| Supersedes | -- |
| Affects | EATP-002 (exporter removed), EATP-008 through EATP-015 |

## Context
Power BI requires its native desktop application -- Windows-only, GUI-driven --
to produce a final .pbix binary and to render the actual visual output. Claude
Code runs in a headless Linux environment and cannot open or drive that
application. The result on EATP-008 was a source-only deliverable (PBIP+TMDL)
still requiring a manual step from Kevin, a hand-drawn SVG approximation
standing in for the real visual, and no way to verify the
actual rendered result the way it can for every other project on the platform.
The .pbix could not be produced, an expected setup parameter never appeared,
and the deliverable could not be closed to Done.

## Decision
Every BI/dashboard deliverable across the platform is built as a FastAPI-served
HTML application using Apache ECharts for every visualization, styled per
docs/governance/design-system.md, following the same pattern already proven in
EATP-003/004/006/007. No project produces a .pbix or any format requiring a
Windows GUI application. Verification uses the same Playwright screenshot step
already required in Phase 4 -- this is now the real, final output,
not an approximation of one.

## Consequences

**Positive**
- Every dashboard is built, run, and visually verified end-to-end
  with no manual step from Kevin
- One consistent technology across all visual deliverables instead of two
- ECharts natively covers nearly every chart type in visualization-guide.md
  with polished, tested rendering instead of hand-drawn SVG
- Zero licensing cost, loaded via CDN, nothing new to install

**Trade-offs**
- EATP-008's presentation layer must be rebuilt (its dbt mart is unaffected)
- platform/semantic/exporters/powerbi.py is removed as obsolete -- dashboards
  call the semantic layer API directly like any other client

## Alternatives considered
- Keep PBIP+TMDL, Kevin completes each of the 8 reports manually in his own
  Power BI Desktop -- rejected: reintroduces an unverifiable manual step for
  every remaining BI project, exactly what this ADR exists to eliminate.
- A different commercial BI tool with its own GUI editor (Tableau, Looker) --
  rejected: same fundamental problem regardless of vendor.
- Grafana -- rejected as the general choice: genuinely scriptable, but its
  visual language is built for ops monitoring, not the enterprise SaaS
  identity in design-system.md.
- A paid charting library (Highcharts, AmCharts) -- comparable quality and
  coverage; ECharts chosen because it needs no commercial license to manage,
  with no loss of capability for this use case.
