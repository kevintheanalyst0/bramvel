# Development Standards

---

## Code

- Python 3.13. Type hints on every public function.
- Formatting and linting: Ruff. Configuration lives in the root `pyproject.toml`.
- Functions do one thing. No function longer than 50 lines without a reason.
- No hardcoded paths, credentials or connection strings. Use environment variables.
- No hardcoded business figures. Import them from `bramvel_platform/lib/parameters.py`, which
  mirrors `docs/business/parameters.md`.

## Quality gate

Every project must pass before closure:

```bash
ruff format --check .
ruff check .
pytest -q
```

Test expectations:

| Code type | Requirement |
|---|---|
| Transformation and business logic | Unit tests, minimum 80% coverage |
| Data pipelines | At least one end-to-end test on a sample |
| SQL models | Row count, uniqueness and referential integrity assertions |
| Notebooks | Not tested, never a deliverable |

- Never run a bare `uv run pytest` at the repository root during project
  development. Scope every test run explicitly to the project being
  validated: `uv run pytest projects/EATP-0XX/tests -q`. The synthetic data
  generator's heavy tests are marked `slow` and excluded by default, but
  explicit scoping is still the correct habit -- it is what keeps memory use
  bounded on a 16GB machine with no swap headroom to spare.
- Never start a new test run while a previous one from this session is still
  running. Wait for it to finish first.

## SQL

- `snake_case` for every identifier. See `docs/engineering/naming.md`.
- Keywords uppercase, identifiers lowercase.
- CTEs over nested subqueries.
- Every model file starts with a comment stating grain and source.

## Git

Branches:

```text
main                    Always working
eatp-0XX/short-slug     One branch per project
```

Commits — Conventional Commits, scoped by project:

```text
feat(eatp-001): add dim_product with SCD2 handling
fix(eatp-008): correct margin calculation in sales mart
docs(catalogs): add inventory turnover formula
chore(platform): bump duckdb to 1.1
```

Rules:

- Small, focused commits. One logical change each.
- Never commit generated data, `.venv/`, credentials or `.env`.
- Tag on project completion: `eatp-001-done`.

## Documentation

- English. Present tense. No filler.
- Tables over prose where the content is structured.
- Every document under `docs/` must be listed in `docs/INDEX.md`.
- Documents are short by design. If a file exceeds ~300 lines, split it.
- Delete obsolete content. Do not leave "Pending" placeholders.

## Session discipline

- Never launch subagents or parallel tasks. Not even one. All work is done
  directly, in series. A subagent is a full separate Claude instance with its
  own context; five in parallel burn through the usage limit five times
  faster. Not negotiable.
- One project at a time. Finish, verify, commit, and only then move to the
  next. Never leave more than one project uncommitted.
- Maximum 4 projects per session. On reaching 4, stop and tell Kevin to open
  a new session -- accumulated context is what makes each subsequent message
  more expensive.
- Never leave servers running in the background when a step ends. Close them
  before moving to the next project.

## Anti-patterns

Explicitly forbidden in this repository:

- Defining the same thing in two files
- Placeholder text committed to `main`
- Business figures invented at the point of use
- New dimensions created without an ADR
- Project state tracked anywhere except `roadmap/ROADMAP.md`
