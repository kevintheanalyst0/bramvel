# Inter — self-hosted variable font

Staged for the platform home's next visual pass (see ADR-018). Not yet wired
into any stylesheet — `tokens.css`, `echarts-theme.js` and `charts.js` all
already declare `Inter` as the font family, but until these files are
referenced with `@font-face`, every one of those declarations silently falls
back to `system-ui`.

## Files

| File | Subset | Weight axis |
|---|---|---|
| `Inter-Variable-latin.woff2` | Basic Latin + Latin-1 (covers all English UI copy, incl. `€`) | 100–900 (variable) |
| `Inter-Variable-latin-ext.woff2` | Extended Latin (accented characters) | 100–900 (variable) |
| `OFL.txt` | SIL Open Font License 1.1 — required alongside redistributed Inter files | — |

Source: Google Fonts' `css2` API for `Inter:wght@100..900` (the actual
variable-font response, not the static per-weight one), 2026-08-06.
Upstream project: https://github.com/rsms/inter

## How to wire it in (next phase, not done yet)

```css
@font-face {
  font-family: 'Inter';
  font-style: normal;
  font-weight: 100 900;
  font-display: swap;
  src: url('/design/static/fonts/Inter-Variable-latin.woff2') format('woff2-variations');
  unicode-range: U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD;
}
@font-face {
  font-family: 'Inter';
  font-style: normal;
  font-weight: 100 900;
  font-display: swap;
  src: url('/design/static/fonts/Inter-Variable-latin-ext.woff2') format('woff2-variations');
  unicode-range: U+0100-02BA, U+02BD-02C5, U+02C7-02CC, U+02CE-02D7, U+02DD-02FF, U+0304, U+0308, U+0329, U+1D00-1DBF, U+1E00-1E9F, U+1EF2-1EFF, U+2020, U+20A0-20AB, U+20AD-20C0, U+2113, U+2C60-2C7F, U+A720-A7FF;
}
```

design-system.md caps weight usage at 600 ("Never use a weight heavier than
600 anywhere"), so in practice only 400/500/600 will ever be requested from
this file — the variable format is chosen anyway because it is one file
covering that whole range at a smaller total size than three static files,
not because the platform needs the full axis.
