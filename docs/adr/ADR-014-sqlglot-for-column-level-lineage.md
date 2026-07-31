# ADR-014 — sqlglot for column-level SQL lineage

| | |
|---|---|
| Status | Accepted |
| Date | 2026-07-30 |
| Supersedes | — |
| Affects | EATP-007 |

## Context

ADR-004 notes that model-level lineage (which table depends on which) comes
for free from dbt's `ref()` graph. EATP-007's charter asks for more than
that: column-level lineage — which specific upstream column produced a given
output column — parsed from dbt's manifest and compiled SQL. dbt does not
compute this itself; the compiled SQL (available per-model in
`manifest.json`'s `compiled_code`, fully rendered with Jinja/`ref()` resolved
to real table names) has to be parsed to trace each output column back
through CTEs, joins and expressions to the columns it reads.

The warehouse's `core` models are not simple `SELECT` statements — see
`bramvel_platform/transform/models/core/facts/fact_sales_line.sql` — multiple
CTEs, several joins per model, computed expressions, a surrogate-key macro.
Hand-written regex over SQL text cannot reliably trace a column through that
shape once it crosses a CTE boundary or a join.

`sqlglot` (30.x) is already present in the resolved dependency graph
transitively (via `dbt-core` → `metricflow`, the same situation ADR-013 found
for `rapidfuzz`), but is not a declared project dependency. It ships a
`lineage()` function built exactly for this: given one output column and a
SQL string, it parses CTEs/joins/expressions and returns the tree of columns
it derives from, down to the base tables referenced.

Validated directly against this warehouse before adopting: parsing every
documented column (456 columns across all 53 dbt models, using each model's
own `compiled_code` and its `schema.yml`-documented column list) succeeded
with zero failures, in under 5 seconds total.

## Decision

Add `sqlglot` as an explicit dependency in `pyproject.toml`, scoped to
`projects/EATP-007/src/parser/`. It parses each dbt model's compiled SQL
(dialect `duckdb`) to produce direct (output column → upstream table.column)
edges; EATP-007 chains these edges across models using dbt's own dependency
graph to build the full multi-hop column lineage from raw sources through
`core`/`mart_*`.

## Consequences

**Positive**

- Correct column-level lineage through CTEs, joins and computed expressions,
  without hand-rolling a SQL parser
- Already resolvable from the existing lockfile — no new package to vet
- Parses the DuckDB dialect the warehouse actually compiles to

**Trade-offs**

- One more explicit dependency to keep current
- Lineage is only as good as `schema.yml` column documentation — a column
  missing from a model's documented column list is invisible to this parser
  (not currently a problem: every `core`/`staging` model documents 100% of
  its columns, per `docs/engineering/etl.md`'s documentation rule)
- Dynamically-assembled SQL (Python f-strings, e.g. the semantic layer's
  `computed` metrics in `bramvel_platform/semantic/engine/computed.py`) is
  not static SQL sqlglot can parse from source; EATP-007 falls back to
  table-level lineage for those, documented as a limitation

## Alternatives considered

- **Rely on `ref()`-derived model-level lineage only** — rejected: satisfies
  ADR-004's lineage note but not this project's charter, which explicitly
  requires column-level lineage.
- **Hand-rolled regex/heuristic column tracing** — rejected: works for a
  single flat `SELECT`, not for the multi-CTE, multi-join shape every `core`
  model in this warehouse actually uses.
- **`dbt` artifacts alone (`catalog.json`)** — rejected: `catalog.json`
  describes physical columns, not which upstream column produced which
  output column.
