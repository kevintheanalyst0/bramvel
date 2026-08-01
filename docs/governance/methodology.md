# Development Methodology

The single, canonical lifecycle for every EATP project. No other document defines phases.

---

## Phase 1 — Load context

1. Read `roadmap/charters/EATP-0XX.md`.
2. Read exactly the files in its *Context to load* table.
3. Verify every dependency is `Done` in `roadmap/ROADMAP.md`.

**Exit condition:** you can state the objective, scope and deliverables without asking Kevin anything.

**Forbidden:** reading unlisted documents, writing code, creating files.

---

## Phase 2 — Design

Kevin gives direction and judges outcomes. He does not write or review
implementation.

Decide every technical or architectural question yourself, using docs/ and
engineering judgement — modelling, structure, algorithms, thresholds, naming,
libraries, file layout, everything. This rule holds in every phase of the project,
not only here.

Present a summary of at most 12 lines: what will be produced in business terms, how
long it takes and how much data it produces, anything in the charter that looks
wrong, and any assumption made. Then wait for approval.

The only thing you may ask Kevin is a simple, non-technical preference — colors,
layout, wording, which of two visual styles he likes better. Ask at most one, in
plain language, with your own recommendation included. Never ask anything that
requires technical understanding to answer.

Forbidden: writing code before approval; asking more than one question; asking
anything resolvable from docs/ or by engineering judgement.

---

## Phase 3 — Build

Create the project under `projects/EATP-0XX/` using this mandatory structure:

```text
projects/EATP-0XX/
  README.md            Objective, how to run, results
  pyproject.toml       Only if the project has Python code
  src/                 Source code
  sql/                 DDL and queries
  tests/               Tests
  notebooks/           Exploration only, never a deliverable
  outputs/             Generated artefacts (gitignored unless small and final)
  docs/                Project-specific documentation only
```

Rules:

- Reuse `bramvel_platform/lib/` before writing new shared code.
- Every table, column and metric name comes from the catalogs. No improvisation.
- Every deliverable listed in the charter must exist.

---

## Phase 4 — Validate

Run and pass:

```bash
ruff format --check .
ruff check .
pytest -q
```

**Long-running commands:** any command expected to exceed 2 minutes runs in
background with output tee'd to a log file. Never wait silently. Never kill a
process based on `free` or `used` memory -- only `available` below 500 MiB, or
a confirmed oom-kill in journalctl -k, justifies intervention.

Report progress every ~4 minutes, one line, no raw numbers (elapsed time, log
paths, memory figures) -- read them internally to form a judgement, report
only the conclusion:

```
Riesgo: Bajo · Avance: ~40%
```

`Riesgo` is Bajo/Medio/Alto, your own read of `available` and the log, not a
raw MemAvailable number. If risk is Alto, stop the process and say so in the
same line: `Riesgo: Alto · Avance: ~60% -- deteniendo el proceso por
seguridad`.

Then verify every acceptance criterion in the charter, one by one, in writing.

**Visual verification (mandatory for any project with a powerbi/ or app/
deliverable):**

1. Start the interface (local server or open the static HTML).
2. Use platform/lib/screenshot.py to capture at least one full-page screenshot.
3. Save it to projects/EATP-0XX/docs/screenshots/.
4. Open the screenshot yourself and check it against docs/governance/
   design-system.md -- correct background (white, not dark), correct accent
   color, correct status pill colors, no leftover theme from a prior version.
5. If it does not match, fix it and re-screenshot. Do not proceed with a
   mismatch and describe it as a limitation instead of fixing it.
6. Only after the screenshot matches does this phase's exit condition count as
   met.

This step exists so Kevin can open a saved image and confirm the result himself
without running anything.

**Exit condition:** all commands pass, all criteria checked.

---

## Phase 5 — Integrate

Check whether the project changed anything permanent. If yes, update the owning file:

| Change | Update |
|---|---|
| New metric | `docs/catalogs/kpi-catalog.md` |
| New dimension or fact | `docs/catalogs/conformed-dimensions.md` + new ADR |
| New business term | `docs/catalogs/glossary.md` |
| New technology | `docs/governance/stack.md` + new ADR |
| New architectural decision | `docs/adr/ADR-0XX-*.md` + `docs/adr/INDEX.md` |
| New document of any kind | `docs/INDEX.md` |

If nothing permanent changed, say so explicitly.

---

## Phase 6 — Close

Closure checklist:

- [ ] All deliverables exist at the paths in the charter
- [ ] All acceptance criteria verified in writing
- [ ] Quality commands pass
- [ ] `projects/EATP-0XX/README.md` documents objective, how to run, and results
- [ ] Permanent knowledge updated (Phase 5) or explicitly declared unchanged
- [ ] `roadmap/ROADMAP.md` status set to `Done`
- [ ] Committed

A project is not done until every box is checked.
