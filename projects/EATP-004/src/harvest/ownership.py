"""Maps a warehouse schema to the EATP project that owns it.

`core` per docs/architecture/platform.md's Ownership table: "Ingestion,
Transformation, Warehouse | EATP-001". `mart_<domain>` per
roadmap/ROADMAP.md's Business Intelligence project names -- provisional,
since no mart_* schema has been built yet (only EATP-001's core layer
exists so far). Domains with no single unambiguous BI project owner
(logistics, customer_service) are left unmapped rather than guessed; a
schema outside `core`/`mart_*` is out of this catalog's scope entirely
(docs/architecture/platform.md: "Consumers read core and mart_* only").
"""

from __future__ import annotations

CORE_OWNER = "EATP-001"

MART_DOMAIN_OWNERS: dict[str, str] = {
    "sales": "EATP-008",
    "inventory": "EATP-009",
    "procurement": "EATP-010",
    "finance": "EATP-011",
    "customer": "EATP-012",
    "hr": "EATP-013",
}

UNASSIGNED = "Unassigned"


def owner_for_schema(schema: str) -> str:
    if schema == "core":
        return CORE_OWNER
    if schema.startswith("mart_"):
        domain = schema[len("mart_") :]
        return MART_DOMAIN_OWNERS.get(domain, UNASSIGNED)
    raise ValueError(f"Schema {schema!r} is out of this catalog's scope (core and mart_* only)")
