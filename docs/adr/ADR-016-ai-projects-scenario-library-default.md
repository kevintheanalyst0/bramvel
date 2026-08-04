# ADR-016 — AI projects default to a pre-authored scenario library, live API optional

| | |
|---|---|
| Status | Accepted |
| Date | 2026-08-02 |
| Supersedes | — |
| Affects | EATP-022 through EATP-026 |

## Context
The 5 AI-category projects were designed assuming a live Anthropic API call at
runtime for generative features. Every interaction with the deployed app would
call a paid, separately-billed API account -- entirely distinct from Kevin's
Claude subscription, which only covers his own development sessions used to
build the repository. Kevin has direct prior experience with this exact
failure mode on an unrelated project, where a rate-limited free-tier API made
a deployed AI feature unusable and produced low-quality output. He does not
intend to fund an ongoing, separately-billed API account indefinitely for a
portfolio piece, and would rather drop these 5 projects entirely than repeat
that experience.

## Decision
Every AI-category project ships with a curated library of realistic,
high-quality example outputs, authored during
construction as static content -- no runtime API call required to produce
them, and no dependency on any subscription once construction is complete. At
runtime, each application checks for a configured ANTHROPIC_API_KEY: if
present and funded, it calls the live Anthropic API for genuinely dynamic
responses; if absent, it serves the closest matching pre-authored scenario,
and the UI states plainly "Demo mode -- showing a representative example."
Model choice for any live path defaults to the smallest model that does the
job well (Haiku first, Sonnet only where quality genuinely requires it).

## Consequences
**Positive**
- Every AI project is fully functional and demoable indefinitely at zero
  ongoing cost, independent of any subscription remaining active
- Demo-mode quality is authored by a frontier model at build time, not
  degraded by a weak free-tier model
- Genuine live capability is one environment variable away when Kevin wants
  to fund a real session
- The demo-mode disclosure keeps the portfolio honest

**Trade-offs**
- Demo mode only handles scenarios in its library -- a genuinely novel
  question outside that set gets no bespoke answer unless live mode is funded
- EATP-025 and EATP-026's core analytical output is already computed from
  real models regardless of mode -- only their natural-language explanation
  layer follows this pattern

## Alternatives considered
- Live API required, no fallback -- rejected: recreates the exact failure
  Kevin experienced before, and leaves the portfolio non-functional the
  moment funding lapses.
- A free-tier third-party model -- rejected: this was the original failure;
  no reason to repeat it.
- Fully static, no live option ever -- rejected: removes the ability to
  demonstrate genuine dynamic capability when Kevin does want to fund a
  real session.
