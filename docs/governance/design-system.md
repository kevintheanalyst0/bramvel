# Visual Design System

Binding visual specification for every dashboard, report, and interface the
platform produces. Companion to docs/governance/visualization-guide.md, which
defines what each project shows; this document defines how everything looks.

Every project whose charter lists a powerbi/ or app/ deliverable loads this file
during Phase 1.

## Philosophy
Dark, data-dense, module-color-coded. Each module is assigned one hue from a fixed
7-color palette; that hue marks its icon, its section label, and its primary chart
series everywhere it appears. Flat 2D rendering, soft area fills, restrained
gridlines — no gradients, no 3D, no drop shadows beyond a soft area fill under
line charts.

## Colors

### Surfaces
| Token | Hex | Use |
|---|---|---|
| App background | #0A0E1A | Page canvas |
| Card surface | #12172A | Card / panel background |
| Card border | #1D2436 | 1px card border |
| Section border | #232A40 | 1px border grouping related cards |

### Text
| Token | Hex | Use |
|---|---|---|
| Text primary | #F2F4F9 | Titles, KPI numbers |
| Text secondary | #8891A6 | Subtitles, labels |
| Text muted | #5C6478 | Axis labels, tertiary text |

### Module palette — 7 hues, fixed assignment
| # | Hex | Name | Assigned to |
|---|---|---|---|
| 1 | #4C7EFF | Blue | Data Warehouse, Sales |
| 2 | #2FBF9E | Teal | Semantic Layer, Inventory |
| 3 | #F0A24B | Amber | KPI Catalog, Procurement |
| 4 | #8B7CF0 | Violet | Metadata Catalog, Advanced Analytics |
| 5 | #3ECF8E | Green | Data Quality, positive status |
| 6 | #6C7AE0 | Indigo | Lineage, Executive |
| 7 | #F0688A | Coral | Customer, secondary accent |

Assign the nearest unused hue to any module not listed; do not add an eighth hue
without an ADR.

### Semantic
| Token | Hex | Background tint |
|---|---|---|
| Success | #34D399 | rgba(52,211,153,0.12) |
| Danger | #F87171 | rgba(248,113,113,0.12) |
| Warning | #FBBF24 | rgba(251,191,36,0.12) |

## Typography
Font family: Inter (Google Fonts). Load via link to fonts.googleapis.com in web
tools; install locally for Power BI authoring.

| Element | Size | Weight |
|---|---|---|
| Section label | 11px, uppercase, 0.06em tracking | 500 |
| Card title | 13-14px | 600 |
| Card subtitle | 11px | 400 |
| KPI number | 28-32px, tabular figures | 700 |
| KPI label | 11px, uppercase | 400 |
| Chart axis / legend | 11px | 400 |

## Spacing and shape
| Token | Value |
|---|---|
| Card radius | 12px |
| Section container radius | 16px |
| Icon badge size / radius | 32px / 8px |
| Card padding | 16-20px |
| Grid gap | 16px |
| Card border width | 1px |

## Iconography
One icon per module, Tabler outline set, ~18px, white, centered inside a 32px
square filled solid with the module's assigned hue. Never hand-draw icon glyphs.
Power BI has no icon-font support; embed the module icon as a static SVG/PNG per
report instead.

## Component patterns
| Component | Structure |
|---|---|
| KPI card | Icon badge + title/subtitle -> big number + trend pill -> optional mini chart |
| Chart card | Icon badge + title/subtitle -> one primary chart filling the body |
| Section container | Bordered wrapper (#232A40) grouping related cards; small uppercase label + icon top-left |
| Status badge | Pill, semantic-color tint background + same-hue text |
| Trend pill | Pill, success/danger tint + arrow + percentage |
| Conversational card (AI projects only) | Question bubble (accent-tinted bg) + answer card (surface bg), may embed stat chips or a small chart inline |

## Chart rendering rules
- Flat 2D only.
- Line: smooth interpolation, area fill under the line at ~12% opacity of the
  line's color, gridlines #1D2436 at 1px.
- Bar: 4px radius on leading corners, moderate width, small gaps.
- Donut: thin ring, segments from the module palette, centered total label.
- Heatmap: single-hue intensity ramp (blue family), light-to-bright on dark bg.
- Network / node diagram: circular nodes colored from the palette, thin
  connecting lines at low opacity, hub node emphasized with larger radius.
- Sankey: flowing bands, 60-70% fill opacity.
- Choropleth map: single-hue intensity ramp by magnitude.
- Scatter / bubble: points colored by category from the palette.
- Gantt / timeline: horizontal rounded bars colored by status or category.
- Waterfall: bars colored green (increase), red (decrease), gray (subtotal).
- Org chart / architecture diagram / lineage graph: gray structural boxes/nodes,
  connecting lines in text-secondary, module hue used only for the node type it
  represents (source, transformation, destination).

## Implementation assets
| Asset | For |
|---|---|
| platform/design/powerbi-theme.json | Import into every Power BI report via View -> Themes -> Browse for themes. Validate its schema against Power BI's current theme documentation the first time EATP-008 imports it. |
| platform/design/tokens.css | CSS custom properties for every custom web tool |
| platform/lib/viz_theme.py | matplotlib rcParams and a Plotly template for notebooks and reports |

No project defines its own colors, fonts, or chart styling. Import these assets.
