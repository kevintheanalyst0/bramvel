# ADR-019 -- Lucide replaces plain-glyph icons on the platform home

| | |
|---|---|
| Status | Accepted |
| Date | 2026-08-06 |
| Supersedes | -- |
| Affects | EATP-027 (`app/static/index.html`) only |

## Context
ADR-018 staged three frontend additions for the platform home's next visual
pass and explicitly deferred one open question instead of deciding it: the
home currently renders every icon as a plain text/unicode glyph (▲ ▦ € ●
etc.) by an existing deliberate convention, and swapping that for a real SVG
icon set is a visual decision, not infrastructure prep. Asked as a simple
aesthetic preference (per this repo's session protocol -- Kevin decides
aesthetics, technical choices are made during the build), Kevin chose to move
to real icons over keeping the glyph convention.

## Decision
Pin **Lucide** (`lucide`, version `1.29.0`) as the icon set, loaded the same
CDN-script way ECharts and Floating UI already are:
`https://cdn.jsdelivr.net/npm/lucide@1.29.0/dist/umd/lucide.min.js`, a
self-contained UMD build exposing a `lucide` global -- no bare imports, no
bundler needed, same zero-build pattern as ADR-015 and ADR-018.

Not wired into `index.html` yet -- lands with the same future visual pass
ADR-018's Motion/Floating UI additions do, replacing the `BI_KPI_ICONS` /
`DP_KPI_ICONS` / `AA_KPI_ICONS` / `AI_KPI_ICONS` glyph maps and the sidebar's
`.dot` markers.

`docs/governance/stack.md` gets one more row in the same table ADR-018 added
rows to.

## Consequences

**Positive**
- Closes the one open question ADR-018 deliberately left for Kevin instead
  of deciding unilaterally.
- Crisp SVG icons instead of unicode glyphs, whose exact rendering already
  varies by OS/browser font -- directly closes part of the "Stripe/Linear
  vs. placeholder" gap ADR-018's context section identified.
- Same zero-build CDN pattern as every other frontend dependency on this
  page; no new delivery mechanism introduced.

**Trade-offs**
- One more external request once wired in (jsdelivr, same origin already in
  use).
- The glyph-to-icon mapping (`BI_KPI_ICONS` etc. in `index.html`) has to be
  redone by hand for every icon currently in use -- not a cost of this ADR
  specifically, just where that work now needs to land.

## Alternatives considered
- **Phosphor Icons** -- has more icons and more weights (thin/light/bold/
  duotone), but Lucide is the more widely adopted default (e.g. shadcn/ui's
  default set) with the more active maintenance cadence, and design-system.md
  calls for flat, minimal iconography where Phosphor's extra weights add
  choice this project does not need.
- **Keep the plain-glyph convention** -- this was the alternative Kevin was
  offered directly and did not choose.
