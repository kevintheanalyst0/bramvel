# ADR-009 — Charter-driven context loading

| | |
|---|---|
| Status | Accepted |
| Date | 2026-07-28 |
| Supersedes | — |
| Affects | Every session with an AI assistant |

## Context

This platform is built with an AI assistant over many sessions. The binding constraint is the context window: reading the full knowledge base on every session is expensive, slow, and grows worse as documentation accumulates over 26 projects. The previous repository required an assistant to read broadly to discover what was relevant, and its roadmap contained no project information at all.

## Decision

Each project has a charter at `roadmap/charters/EATP-0XX.md` containing a **Context to load** table naming the exact files required, with a reason for each. The assistant reads the project rules, the charter, and only those files. Documentation is written short and single-purpose; every topic has exactly one owning file; catalogs are structured as lookup tables so a single row can be used without reading the file.

## Consequences

**Positive**

- Session cost is bounded by the charter, not by the size of the knowledge base
- Documentation can grow indefinitely without increasing per-project cost
- Relevance is decided once, deliberately, and recorded — not rediscovered every session
- A missing document surfaces immediately as a gap in the charter

**Trade-offs**

- Charters must be maintained; a stale charter causes a bad session
- Writing 26 charters up front is real work before any project starts
- An assistant may need a document the charter omits, which requires asking rather than reading freely

## Alternatives considered

- **Read the whole knowledge base each session** — rejected: cost scales with documentation size, which is the constraint being managed.
- **Semantic search over the documentation** — rejected: adds infrastructure, and retrieval quality is less reliable than an explicit curated list.
- **One long context file** — rejected: this is the design that failed previously, because it grows without bound and cannot be selectively loaded.
