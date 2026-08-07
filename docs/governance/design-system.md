# Visual Design System

Binding visual specification for every dashboard, report, and interface the
platform produces. Companion to docs/governance/visualization-guide.md, which
defines what each project shows; this document defines how everything looks.

Every project whose charter lists a powerbi/ or app/ deliverable loads this file
during Phase 1.

## Philosophy
Light, clean, premium enterprise SaaS -- closer to Stripe or Linear than to a
dense BI dashboard. White canvas, one signature accent color for every
interactive element, soft shadows instead of hard borders, generous padding.
A separate small palette of muted hues exists only to color-code each module's
icon badge -- it never appears on buttons, links, or active states.

## Colors

### Surfaces
| Token | Hex | Use |
|---|---|---|
| Page background | #FFFFFF | Main content area |
| Sidebar background | #FAFAFA | Left navigation panel, thin right border |
| Card surface | #FFFFFF | Card background, soft shadow, thin border |
| Card border | rgba(0,0,0,0.06) | Paired with card shadow |
| Divider | #EAEAEC | Sidebar border, section dividers |

### Text
| Token | Hex | Use |
|---|---|---|
| Text primary | #16181D | Titles, KPI numbers, nav labels |
| Text secondary | #6B7280 | Subtitles, descriptions, inactive nav |
| Text muted | #9CA3AF | Timestamps, placeholder, tertiary |

### Primary accent -- ONE color, used everywhere interactive
| Token | Hex | Use |
|---|---|---|
| Accent | #4F63E8 | Primary button, active nav item, tab underline, links, focus ring |
| Accent tint | #EEF1FE | Active nav row background, selected states |

Never substitute a module hue for the accent. The accent is the single color
that says "this is clickable / active / brand".

### Module palette -- 7 hues, icon badges only, fixed assignment
| # | Hex | Name | Assigned to |
|---|---|---|---|
| 1 | #4F63E8 | Blue | Data Warehouse, Sales |
| 2 | #12B5A0 | Teal | Semantic Layer, Inventory |
| 3 | #E8A33D | Amber | KPI Catalog, Procurement |
| 4 | #7C5CE0 | Violet | Metadata Catalog, Executive, AI Copilot |
| 5 | #1E8E3E | Green | Data Quality, Sales Forecasting |
| 6 | #E8637A | Coral/Rose | Customer, Financial |
| 7 | #F0688A | Pink | secondary accent, overflow |

Assign the nearest unused hue to any module not listed; do not add an eighth
without an ADR.

### Status pills -- map directly to roadmap/ROADMAP.md status values
| Roadmap status | Pill label | Background | Text |
|---|---|---|---|
| Done | "Production ready" | #E7F7EE | #15803D |
| In progress / In validation | "In progress" | #FEF3E2 | #B45309 |
| Not started / In design | "Planned" | #F3F4F6 | #6B7280 |

### Semantic (trend indicators, alerts)
| Token | Hex |
|---|---|
| Positive | #16A34A |
| Negative | #DC2626 |
| Warning | #B45309 |

## Typography
Font family: Inter, self-hosted variable woff2 (see ADR-018) --
`platform/design/static/fonts/`, loaded via `@font-face` in `tokens.css`.

| Element | Size | Weight |
|---|---|---|
| Brand wordmark (sidebar logo lockup, platform home only) | 22px | 600 |
| Page title | 30px | 600 |
| Card title | 13-14px | 600 |
| Body / description | 13-14px | 400 |
| Nav label | 13px | 400 (500 when active) |
| KPI number | 24-28px, tabular figures | 600 |
| KPI label | 11-12px, uppercase optional | 400 |
| Meta row (owner, version, etc.) | 12px | 400, label in text-muted |
| Trend text | 12px | 500, with a small up/down arrow icon |

Never use a weight heavier than 600 anywhere.

Page title was 22-24px until 2026-08-06, when Kevin commissioned a specific
reference mockup (logo + larger wordmark + larger page title) for the
platform home and asked to match it exactly -- 30px is that reference's
size, implemented in `platform/design/tokens.css`'s `--fs-xl`. Not yet
verified against every other project's own page title; if a project titled
at the old 22-24px looks inconsistent next to the platform home, that's
this change, not a bug.

## Spacing and shape
| Token | Value |
|---|---|
| Card radius | 12px |
| Button / tab / icon-badge radius | 8-10px |
| Pill radius | 999px |
| Card padding | 20-24px |
| Grid gap | 16-20px |
| Sidebar width | 240-260px |

Card shadow: 0 1px 2px rgba(0,0,0,0.04), 0 4px 12px rgba(0,0,0,0.04).

## Layout patterns

| Component | Structure |
|---|---|
| App shell | Fixed left sidebar (sections: Platform, Capabilities, Management) + top bar (breadcrumb, search, notifications, avatar) + main content area |
| Sidebar nav item | Icon + label; active = accent-tint background, accent text/icon; inactive = text-secondary |
| Page header | Title + status pill -> description -> primary button (accent, solid, white text) -> meta row (owner / area / domain / last updated / version) in text-muted labels with text-primary values |
| KPI row | 4-5 cards: small flat colored icon (no badge box) + label -> big number -> small trend text with arrow + comparison period |
| Tab bar | Horizontal tabs, active tab has accent underline + accent text, inactive text-secondary |
| Module/capability card | Icon badge (solid module hue, white icon, 10px radius) + title + one-line description -> status pill |
| Data model / architecture diagram | Light gray boxes (#F3F4F6 fill, #16181D text, thin border), connecting lines in text-muted |
| Code panel | Light editor background (#F8F8FA), syntax highlighting, monospace font |
| Table (ETL pipelines, etc.) | White rows, thin dividers, status shown as small colored pill or icon per row |
| Demo mode badge | Pill pequeño, texto "Demo mode" o "Live", visible en cualquier pantalla de IA que use el scenario library o la API en vivo respectivamente |

## Chart rendering rules
- Flat 2D only. No gradients beyond a soft area-fill wash under line charts.
- Line: smooth interpolation, area fill under the line at ~8% opacity of accent,
  gridlines #F0F0F2 at 1px.
- Bar: 6px radius on leading corners.
- Donut: thin ring, segments from the module palette, centered total label.
- Heatmap: single-hue intensity ramp, pale tint (low) to deep hue (high).
- Network / architecture / lineage diagram: light gray structural boxes, thin
  muted connecting lines, module hue only on the specific node type it marks.
- Sankey: flowing bands, 40-50% fill opacity.
- Choropleth map: single-hue intensity ramp by magnitude.
- Scatter / bubble: points colored by category from the module palette.
- Gantt / timeline: horizontal rounded bars colored by status or category.
- Waterfall: green (increase), red (decrease), gray (subtotal).

## Chart execution standard

| Nunca | Siempre |
|---|---|
| Tooltip default del navegador/ECharts | Tooltip propio: fondo blanco, sombra suave, tipografia Inter |
| Relleno plano bajo una linea o area | Degradado lineal ~20% -> 0% de opacidad |
| Gráfica sin interactividad al pasar el cursor | emphasis.focus activo, blur en series no enfocadas, hoverAnimation |
| Gráfica aparece sin animación | animationDuration 800ms, easing cubicOut |
| Etiqueta central de dona sin espaciado | lineHeight y padding explicitos entre lineas -- nunca texto encimado |
| Cuadrícula completa (horizontal + vertical, gruesa) | Solo horizontal, 1px, --border-divider |
| Barras con esquinas rectas | 6px de radio en el borde de salida |
| Bubble chart con color solido plano | Degradado radial suave por burbuja |
| Card sin estado de carga | Skeleton o spinner mientras cargan los datos |
| Usar un chart poco comun (Sankey, network, waterfall) solo por variedad | Usar el chart que visualization-guide.md asigna a ese dominio, siempre |
| Chart de una sola serie cuando hay comparación disponible (vs año anterior, vs meta) | Mostrar la comparación -- nunca un número aislado si hay contexto disponible |

Todo chart se construye llamando a una función de `platform/design/static/charts.js`.
Ningún proyecto escribe un objeto de configuración de ECharts desde cero.

## Implementation assets
| Asset | For |
|---|---|
| platform/design/echarts-theme.js | ECharts theme registered as 'bramvel' before rendering any chart |
| platform/design/static/charts.js | Premium chart builder functions (line, area, bar, donut, heatmap, sankey, waterfall, scatter, bubble, gantt, network graph, KPI card) with default hover interactivity, tooltip, animation and gradients -- see "Chart execution standard" above |
| platform/design/tokens.css | CSS custom properties for every custom web tool |
| platform/lib/viz_theme.py | matplotlib rcParams and a Plotly template |
| platform/lib/screenshot.py | Automated visual verification, see methodology.md Phase 4 |

No project defines its own colors, fonts, or chart styling.
