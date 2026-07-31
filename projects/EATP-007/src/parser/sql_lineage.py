"""Direct (one-hop) column lineage for a single dbt model, via
`sqlglot.lineage` (ADR-014) over its compiled SQL.

This module never chases lineage across more than one model. It doesn't
need to: `sqlglot.lineage` already walks every CTE and join *inside* one
model's compiled SQL down to the physical tables it selects from -- which,
for a `core` model, are the already-materialised `stg`/`core` relations
named in its `ref()`s, not their own upstream SQL. Calling this function for
every column of every model and taking the union of the results is already
the complete multi-hop graph: a `core` column's edge lands on a `stg`
column, and that `stg` column has its own edge (from its own call to this
function) landing on a `raw` column. `src/graph/build.py` is what walks
that union as a graph; this module only ever produces one hop.
"""

from __future__ import annotations

from dataclasses import dataclass

from eatp007_parser.manifest import Manifest, Relation
from eatp007_parser.star_expand import expand_ctes
from sqlglot import exp
from sqlglot.lineage import lineage


@dataclass(frozen=True)
class ColumnRef:
    relation_id: str
    column: str


@dataclass(frozen=True)
class ColumnEdge:
    downstream: ColumnRef
    upstream: ColumnRef | None  # None when the source is a literal/constant or unresolved
    note: str | None = None  # set when `upstream` is None: the constant expression, or why


def _leaves(node):
    if not node.downstream:
        yield node
    for child in node.downstream:
        yield from _leaves(child)


def _sole_raw_dependency(manifest: Manifest, relation: Relation) -> Relation | None:
    """The one raw/mdm source a staging model reads, when it has exactly one.

    `dbt-duckdb`'s `external_location` config compiles `source('raw', ...)`
    directly to `FROM 'bramvel_platform/data/raw/<table>/*.parquet'` --  a
    file-glob literal, not a schema-qualified relation name -- so sqlglot's
    parsed `Table` node for it can never match `Manifest.by_location`.
    `docs/engineering/etl.md`'s "one model per source table" rule (verified
    against the current manifest: every staging model depends on exactly one
    source) makes this unambiguous: whatever unresolved table literal shows
    up in a staging model's lineage, it's this one.
    """
    upstream = [
        manifest.relations[uid]
        for uid in relation.depends_on
        if uid in manifest.relations and manifest.relations[uid].layer in ("raw", "mdm")
    ]
    return upstream[0] if len(upstream) == 1 else None


def direct_edges(manifest: Manifest, relation: Relation, column: str) -> list[ColumnEdge]:
    """Every upstream (relation, column) pair `relation.column` derives from,
    one hop back. Empty for a relation with no compiled SQL (a source or a
    seed -- lineage starts there, it doesn't need explaining further).
    """
    downstream = ColumnRef(relation.unique_id, column)
    if relation.compiled_code is None:
        return []

    fallback_source = _sole_raw_dependency(manifest, relation)

    try:
        expanded_sql = expand_ctes(relation.compiled_code, dialect="duckdb")
    except Exception:
        expanded_sql = relation.compiled_code

    try:
        root = lineage(column, expanded_sql, dialect="duckdb")
    except Exception as exc:
        return [ColumnEdge(downstream, None, f"unresolved: sqlglot could not parse ({exc})")]

    edges: list[ColumnEdge] = []
    seen: set[tuple] = set()
    for leaf in _leaves(root):
        if isinstance(leaf.source, exp.Table):
            database, schema = leaf.source.catalog, leaf.source.db
            table_name = leaf.source.name
            column_name = leaf.name.rsplit(".", 1)[-1]
            upstream_relation = (
                manifest.by_location(database, schema, table_name) or fallback_source
            )
            if upstream_relation is None:
                key = ("unresolved-table", table_name, column_name)
                note = f"unresolved: table '{table_name}' not found in the dbt manifest"
                upstream = None
            else:
                key = (upstream_relation.unique_id, column_name)
                note = None
                upstream = ColumnRef(upstream_relation.unique_id, column_name)
        else:
            expr_sql = leaf.expression.sql(dialect="duckdb")
            key = ("constant", expr_sql)
            note = expr_sql
            upstream = None

        if key in seen:
            continue
        seen.add(key)
        edges.append(ColumnEdge(downstream, upstream, note))

    return edges


def all_direct_edges(manifest: Manifest) -> list[ColumnEdge]:
    """Every direct edge for every documented column of every dbt model in
    the manifest -- the raw material `src/graph/build.py` assembles into the
    full multi-hop lineage graph.
    """
    edges: list[ColumnEdge] = []
    for relation in manifest.relations.values():
        if relation.kind != "model":
            continue
        for column in relation.columns:
            edges.extend(direct_edges(manifest, relation, column))
    return edges
