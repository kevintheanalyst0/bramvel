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

Produce a design proposal containing:

- Restated objective in one paragraph
- Data model changes (tables, columns, grain) if any
- Component list with file paths
- Dependencies on existing platform code
- Anything in the charter you believe is wrong or missing
- Open questions

**Exit condition:** Kevin writes an explicit approval.

**Forbidden:** writing any code or creating any file.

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

Then verify every acceptance criterion in the charter, one by one, in writing.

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
