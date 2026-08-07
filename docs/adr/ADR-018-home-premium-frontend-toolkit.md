# ADR-018 -- Motion, Floating UI and self-hosted Inter for the platform home's next visual pass

| | |
|---|---|
| Status | Accepted |
| Date | 2026-08-06 |
| Supersedes | -- |
| Affects | EATP-027 (`app/static/index.html`, `platform/design/`) only |

> **Same-day correction (2026-08-06, before any wiring landed):** the
> Floating UI paragraph below originally claimed
> `floating-ui.dom.umd.min.js` is self-contained. Verified in a real browser
> while actually wiring it in and that's false -- its UMD wrapper calls
> `require("@floating-ui/core")` / reads a `FloatingUICore` global rather
> than bundling it. Corrected in place rather than superseded: the decision
> (Floating UI, pinned `1.8.0`, CDN, no bundler) is unchanged, only this
> loading-mechanism detail was wrong, and nothing had yet been built on the
> incorrect claim.

## Context
Kevin asked to prepare the platform home (EATP-027's `index.html`, the
single-page app all 27 projects link back to) for a future visual pass
targeting the polish of Stripe, Linear, Vercel and Arc -- without changing
any layout, CSS or component yet. That page is currently plain HTML/CSS/JS
with ES modules, no framework and no build step; its only existing runtime
dependency is Apache ECharts loaded via a `<script>` tag from jsdelivr
(ADR-015). `docs/governance/design-system.md` already specifies "premium
enterprise SaaS -- closer to Stripe or Linear" and an Inter typeface, and
already documents a native-only interaction layer (`::view-transition-*`,
CSS keyframes) -- but three concrete gaps stand between that spec and the
page as built:

1. **Inter is declared three times (`tokens.css`, `echarts-theme.js`,
   `charts.js`) and loaded nowhere.** No `<link>`, `@font-face` or `@import`
   exists anywhere in the repo. Every one of those declarations has always
   silently fallen back to `system-ui`.
2. **No floating-element primitive.** design-system.md's own layout spec
   calls for a top bar with search/notifications/avatar, none of which
   exist on the home yet -- any dropdown, popover or tooltip added to reach
   that spec needs real collision/flip positioning, which plain CSS
   `position: absolute` cannot do correctly near viewport edges.
3. **No motion primitive beyond CSS transitions/keyframes.** The page
   already uses two: the native View Transitions API for same-document
   navigation, and hand-written `@keyframes` for the leave-page fade. Both
   are fine for what they do. Neither gives spring physics, staggered
   reveals or scroll-linked effects -- the kind of motion that reads as
   "Linear/Vercel" rather than "a fade was added."

Per `docs/governance/stack.md`, adding a technology requires an ADR and a
`stack.md` update in the same commit; this is that ADR. No other page,
project or module was evaluated -- scope is the platform home only.

## Decision
Prepare, but do not yet wire in, three additions:

1. **Self-host Inter** (SIL OFL) as a variable font, two subsets (latin,
   latin-ext), fetched from Google Fonts' actual variable-font `css2`
   response (`Inter:wght@100..900`) rather than static per-weight files --
   one file per subset covers the full weight axis at a smaller combined
   size than three static files would be. Landed at
   `platform/design/static/fonts/` with `OFL.txt` and a README documenting
   the exact `@font-face` block for the next phase to drop in. Self-hosted
   rather than linked from Google's CDN: one fewer external origin on the
   page's critical rendering path, consistent with every other visual
   asset already living under `platform/design/`.
2. **Floating UI** (`@floating-ui/dom`, pinned `1.8.0`), loaded the same
   way ECharts already is -- classic `<script>` tags against jsdelivr's UMD
   builds. Two of them, in order: `@floating-ui/core@1.8.0`'s
   `floating-ui.core.umd.min.js` first (exposes a `FloatingUICore` global,
   self-contained), then `@floating-ui/dom@1.8.0`'s
   `floating-ui.dom.umd.min.js` (exposes `FloatingUIDOM`, reads
   `FloatingUICore` off the global scope rather than bundling it -- loading
   only the second script leaves every `FloatingUIDOM` method silently
   broken, which is what the correction above caught).
3. **Motion** (`motion`, pinned `13.0.0` -- the project formerly named
   Motion One/Framer Motion, now one package with a framework-agnostic DOM
   API), loaded via jsdelivr's dependency-resolving `+esm` endpoint in a
   `<script type="module">` `import`. Its own `dist/es/index.mjs` re-exports
   from a bare `framer-motion/dom` specifier that a plain browser `<script
   type="module">` cannot resolve without a bundler or import map --
   jsdelivr's `+esm` rewrites that internally, which is why it is the entry
   point pinned here rather than the raw dist file.

Neither library is referenced by `index.html` yet. This ADR authorizes their
use; the next phase wires them in alongside the actual layout/CSS changes,
verified the normal way (Playwright screenshot, methodology.md Phase 4).

`docs/governance/stack.md`'s "Analytics and applications" table gets a new
row for each; ECharts's existing "one charting engine" rule is untouched --
neither addition renders a chart.

## Consequences

**Positive**
- Closes a real, previously invisible gap: Inter was never actually
  rendering anywhere on the platform despite being the documented,
  three-times-declared typeface.
- Both JS libraries follow the exact CDN pattern ECharts already
  established (ADR-015) -- no bundler, no `package.json`, no build step
  introduced; the "serve this exact same frontend unchanged" static-export
  path in `app/main.py`'s docstring stays true.
- Both are small (Floating UI's DOM core is ~1KB gzipped core logic plus
  positioning middleware; Motion's hybrid engine is WAAPI-backed, not a
  from-scratch JS animation loop) and independently a top pick in their
  category -- Floating UI is Popper's maintained successor; Motion is the
  animation engine used inside Framer itself.
- Pinned exact versions (not `@latest`), so nothing changes underneath the
  next phase without a deliberate version bump.

**Trade-offs**
- Two more external CDN requests once actually wired in (jsdelivr, same
  origin ECharts already uses -- not a new origin on the page).
- `motion`'s only zero-build browser path is jsdelivr's `+esm` transform,
  not the package's own raw file -- a light dependency on jsdelivr's
  rewriting rather than a file this repo fully controls the contents of.
  Accepted because vendoring the raw ESM ourselves would still need that
  same bare-specifier problem solved by hand, and pinning the version
  bounds jsdelivr's output to what that exact release produces.
- Committing binary font files (~133KB total for both subsets) to the repo,
  versus a Google Fonts `<link>` costing nothing in repo size. Accepted:
  self-hosting fonts is the current performance/privacy best practice, and
  133KB is small next to the platform's existing warehouse/data assets.

## Alternatives considered
- **Google Fonts `<link>` for Inter** -- rejected: an extra external origin
  in the critical rendering path for no benefit over self-hosting, and
  every other visual asset here already lives under `platform/design/`.
- **Popper.js instead of Floating UI** -- rejected: Popper is in
  maintenance mode; its own docs point adopters to Floating UI as the
  successor.
- **GSAP instead of Motion** -- rejected: commercial license required for
  some plugins (e.g. SplitText, MorphSVG) that a premium redesign would
  likely reach for; Motion's WAAPI-backed engine covers springs, gestures
  and scroll-linked effects under MIT with no plugin tier.
- **A CSS utility framework (Tailwind)** -- rejected for this page: needs a
  build step (PostCSS/CLI) this project deliberately has none of; the
  page's actual CSS is a few hundred lines of hand-written custom
  properties already, not the scale utility classes solve for.
- **An icon library (Lucide, Phosphor)** -- deferred, not rejected: the
  home currently uses plain-glyph icons by an existing deliberate
  convention (see `index.html`'s own comment on it). Swapping that is a
  visual decision for the redesign phase itself, not infrastructure prep --
  raised separately, not decided here.
- **Vendoring Motion's raw files locally instead of jsdelivr's `+esm`** --
  rejected: its entry file imports a bare `framer-motion/dom` specifier
  that only resolves through a bundler, an import map, or jsdelivr's own
  rewriting -- hand-vendoring would mean also vendoring and patching that
  sub-dependency, more surface area than pinning one CDN URL.
