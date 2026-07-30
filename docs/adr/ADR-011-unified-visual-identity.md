# ADR-011 -- Adopt a unified visual identity and per-project visualization strategy

| | |
|---|---|
| Status | Accepted |
| Date | 2026-07-29 |
| Supersedes | -- |
| Affects | Every one of the 26 EATP projects |

## Context
Fifteen-plus of the 26 projects produce a visible interface. Left undefined,
each would invent its own colors, chart types and layout as it is built,
producing a portfolio that reads as 26 unrelated tools rather than one platform,
and likely defaulting to generic line charts regardless of fit. Kevin defined a
target visual identity and a specific chart-type strategy for every project
before construction began, precisely to avoid this.

## Decision
A single visual language is defined in docs/governance/design-system.md (colors,
typography, spacing, component patterns) and docs/governance/visualization-guide.md
(which visualization each project uses and why), implemented as shared assets:
platform/design/powerbi-theme.json, platform/design/tokens.css,
platform/lib/viz_theme.py. Every project's charter loads both documents during
Phase 1; none invents its own palette or chart type.

## Consequences

**Positive**
- One coherent look and a deliberate, justified chart choice across all 26 projects
- A palette or mapping change happens in one place
- No project re-derives decisions Kevin already made

**Trade-offs**
- The Power BI theme's advanced schema is unvalidated until EATP-008 first
  imports it
- Extending the module palette or the visualization mapping requires editing the
  shared documents, not improvising per project

## Alternatives considered
- Each project chooses its own look and chart types -- rejected: this is the
  fragmentation and line-chart-default problem the ADR exists to prevent.
- Define only the color/typography system, leave chart selection to each
  project's own judgment -- rejected: the specification is chart-type-specific
  per domain (Sankey for Procurement, waterfall for Finance) and that
  specificity would be lost.
