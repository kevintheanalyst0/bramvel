# ADR-013 — rapidfuzz for probabilistic record matching

| | |
|---|---|
| Status | Accepted |
| Date | 2026-07-30 |
| Supersedes | — |
| Affects | EATP-005 |

## Context

EATP-005 (Master Data Management) must match customer records deterministically
on email and phone, and probabilistically on name and address, per its charter.
Supplier deduplication similarly needs fuzzy name/address comparison. Neither
`polars` nor the standard library scores string similarity. `rapidfuzz` is
already present in the resolved dependency graph transitively (via
`dbt-core` → `metricflow`), but was not a declared project dependency and
using an undeclared transitive package directly is fragile — it can
disappear on an unrelated `dbt-core` upgrade.

## Decision

Add `rapidfuzz` as an explicit dependency in `pyproject.toml`, scoped to
`projects/EATP-005/src/matching/`. It backs the probabilistic-matching stage
of customer matching (name + address similarity) and supplier deduplication
(name + address similarity). Deterministic matching (phone, email) uses plain
string normalization, no library needed.

## Consequences

**Positive**

- C-optimized Levenshtein/Jaro-Winkler-family string similarity without
  hand-rolling edit-distance code
- Already resolvable from the existing lockfile — no new packages to vet

**Trade-offs**

- One more explicit dependency to keep current
- Similarity scores need a tuned threshold per attribute; a wrong threshold
  trades precision for recall — mitigated by measuring both against the
  generator's ground truth (`docs/engineering/synthetic-data.md`) before
  accepting a threshold

## Alternatives considered

- **Hand-rolled Levenshtein distance** — rejected: reimplementing a
  well-tested string-similarity library for no benefit.
- **`recordlinkage` / `dedupe` (full MDM frameworks)** — rejected: neither is
  in the dependency graph today: both pull in scikit-learn and additional
  heavyweight dependencies for a probabilistic-matching need this project's
  scope covers with direct blocking + scoring.
- **jellyfish** — rejected: smaller feature set, and not already present in
  the dependency graph unlike `rapidfuzz`.
