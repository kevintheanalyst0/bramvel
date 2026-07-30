# Visualization Guide

Binding specification of which visualization each project uses and why.
Companion to docs/governance/design-system.md, which defines how everything looks;
this document defines what each project shows and which chart type communicates
it best.

Every project whose charter lists a powerbi/ or app/ deliverable loads this file
during Phase 1, alongside design-system.md.

## Philosophy
The platform must feel like one world-class enterprise SaaS product built for
Bramvel Retail Group, not 26 independent dashboards. Every visualization exists
because it communicates its domain's information better than any alternative,
never merely for variety. Do not default to a line chart. Do not repeat the same
chart type across adjacent projects if a more specific one fits better.

## Global rules
- Choose from: line, area, bar, horizontal bar, stacked bar, heatmap, scatter,
  bubble, sankey, waterfall, treemap, choropleth map, org chart, node graph,
  architecture diagram, lineage diagram, timeline, gantt, forecast band,
  enterprise table, catalog list, KPI card.
- Every chart choice must be justified by what it needs to communicate. If the
  only reason for a choice is "for variety," pick a different one.
- AI projects must never look like a plain chat window.

## Per-project visualization mapping

### Enterprise Data Platform

EATP-001 Enterprise Data Warehouse
- Primary: architecture diagram (data sources -> landing zone -> warehouse ->
  data marts -> consumption layer)
- Secondary: capacity utilization, load time, pipeline status, storage

EATP-002 Enterprise Semantic Layer
- Primary: semantic node graph (entities, relationships, metrics, dimensions)
- Secondary: certified metrics count, coverage %, business domains

EATP-003 Enterprise KPI Catalog
- No charts. Reads as a modern enterprise catalog: search bar, categories, owner,
  definition, formula, frequency, status, certification badge.

EATP-004 Enterprise Metadata Catalog
- No charts. Reads as an enterprise asset explorer: tables, views, reports,
  glossary, tags, classifications, relationships.

EATP-005 Enterprise Master Data Management
- Primary: Golden Record profile (master profile, matches, duplicates,
  confidence score, entity relationships)

EATP-006 Enterprise Data Quality Platform
- Primary: quality gauge
- Secondary: radar chart, time-series score evolution, failed-rules list,
  quality by domain

EATP-007 Enterprise Data Lineage Framework
- Primary: lineage graph (source -> transformations -> destinations -> flow)
- Virtually no traditional charts.

### Business Intelligence

EATP-008 Sales Intelligence: time series, funnel, geographic map, top products,
sales evolution.

EATP-009 Inventory Intelligence: warehouse heatmap, stock aging, coverage,
inventory by location. Avoid a plain line chart.

EATP-010 Procurement Intelligence
- Primary: Sankey (Supplier -> Category -> Purchases -> Centers -> Cost)
- Secondary: spend analysis, supplier scorecards

EATP-011 Financial Intelligence
- Primary: waterfall chart
- Secondary: income statement, cash flow, budget vs actual, financial KPIs

EATP-012 Customer Intelligence: customer journey, funnel, cohorts, lifetime
value, segmentation.

EATP-013 Human Resources Intelligence: org chart, headcount, hiring, turnover,
distribution by area.

EATP-014 Executive Dashboard Platform
- The cleanest screen in the platform. Only: strategic KPIs, alerts, trends,
  executive summary. More white space than any other project.

EATP-015 Operational Performance Analytics: OEE, timeline, production,
incidents, performance by plant.

### Advanced Analytics

EATP-016 Sales Forecasting: historical, forecast, confidence interval.

EATP-017 Demand Prediction
- Primary: demand heatmap (products x weeks x intensity)

EATP-018 Customer Segmentation
- Primary: scatter plot, ML-generated clusters

EATP-019 Inventory Optimization
- Primary: bubble chart, one bubble per SKU, sized/positioned by value,
  turnover, risk, inventory

EATP-020 Pricing Optimization
- Primary: elasticity curve, price, demand, margin, optimal point

EATP-021 Operational Forecasting
- Primary: Gantt chart
- Secondary: capacity, planning, future production

### Artificial Intelligence

AI must feel integrated into the business flow, never like a plain chat window.

EATP-022 Enterprise AI Business Copilot: conversational panel accompanied by
insights, auto-generated charts, suggested actions, business context.

EATP-023 Executive AI Assistant: reads as an executive briefing, daily summary,
risks, opportunities, highlighted KPIs, recommendations.

EATP-024 Natural Language Analytics: large search box, the natural-language
question, the generated SQL, the resulting visualization, an explanation, and
sources used.

EATP-025 Intelligent Recommendations: intelligent cards, each with expected
impact, confidence level, estimated savings, recommended action, priority.

EATP-026 AI Assisted Decision Support: simulation screen supporting "what-if"
scenarios, financial impact, operational impact, risks, confidence level, final
recommendation.

## Objective
The result must feel like a world-class enterprise SaaS platform, built
exclusively for Bramvel Retail Group: unique visual identity, impeccable UX,
clear hierarchy, abundant white space, reusable components, and domain-specific
visualizations. The person using it should feel they are using a premium product
from a major tech company, not a collection of independent dashboards.
