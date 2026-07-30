# ADR-012 — Playwright for automated visual verification

| | |
|---|---|
| Status | Accepted |
| Date | 2026-07-30 |
| Supersedes | — |
| Affects | `docs/governance/methodology.md` Phase 4, every project with a `powerbi/` or `app/` deliverable |

## Context

ADR-011 defined one visual identity for the whole platform, but nothing
verified that a project's built interface actually matched it. EATP-003
shipped with its dark-theme tokens correctly applied at build time, and
still needed a manual correction pass once Kevin compared it against his
actual reference image — the mismatch was only caught because he looked at
it, not because any project step required it. A written specification is
not the same thing as a screenshot that proves the specification was
followed.

## Decision

Every project whose charter lists a `powerbi/` or `app/` deliverable must
capture a full-page screenshot of its built interface during Phase 4 —
Validate, before that phase's exit condition counts as met, and save it to
`projects/EATP-0XX/docs/screenshots/` so Kevin can open it directly without
running anything. The capture is automated with Playwright
(`platform/lib/screenshot.py`); checking the result against
`docs/governance/design-system.md` is not — a human (or the agent, honestly)
still has to look at the image, since a script can save a screenshot of the
wrong theme just as easily as the right one.

## Consequences

**Positive**

- A design-system mismatch is caught before a project closes, not after
  Kevin happens to open the interface himself
- Kevin can review a saved image without starting a server or reading code
- The same mechanism works for every future `app/` or `powerbi/`-adjacent
  project without each one inventing its own way to capture a screenshot

**Trade-offs**

- Playwright's Chromium build is a real, if one-time, dependency to install
  (`uv add playwright`, `uv run playwright install chromium`) — heavier than
  the rest of the stack's footprint
- `--with-deps` needs root to install Chromium's OS-level libraries via apt;
  in a sandbox without root, the same packages can be `apt-get download`ed
  and extracted without installing, with `LD_LIBRARY_PATH` pointed at the
  result instead (`platform/lib/screenshot.py` looks for this automatically)
  — a workaround, not something every environment should need
- A screenshot only proves the page rendered with the right tokens at one
  moment; it does not replace the interaction testing `docs/governance/
  methodology.md` already expects elsewhere

## Alternatives considered

- **Manual visual check only, no saved artefact** — rejected: this is
  exactly what already happened for EATP-003's first build, and it missed
  the mismatch until Kevin caught it himself after the fact.
- **A DOM/CSS assertion test instead of a screenshot** (e.g. asserting a
  computed style equals a hex value) — rejected for this purpose: it can
  confirm a CSS variable resolved correctly without confirming the page
  looks right as a whole (layout, spacing, an old cached asset, a broken
  font load) — the thing Kevin can actually judge is the image, not an
  assertion.
