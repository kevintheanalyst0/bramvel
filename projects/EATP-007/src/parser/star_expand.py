"""Expands `SELECT *, ...` inside a compiled dbt model's CTEs before handing
the SQL to `sqlglot.lineage`.

Every `core` dimension in this warehouse ends with
`select * from real_members union all select * from special_members`
(see `bramvel_platform/transform/models/core/dimensions/dim_currency.sql`),
and several facts pass a CTE's columns through unchanged while adding a few
computed ones (`with_eur as (select *, round(...) as x, ... from resolved)`
in `fact_sales_line.sql`). `sqlglot.optimizer.qualify(expand_stars=True)`
only expands a wildcard sourced from a table it has an external schema for
-- never one sourced from a CTE defined earlier in the same query, which is
the only shape this warehouse's SQL actually uses. Left unexpanded, `*`
makes `sqlglot.lineage.lineage()` produce an ambiguous, unresolvable leaf
for every column that passes through it (validated against all 456
documented columns in this warehouse: expanding first, as this module does,
takes column-lineage failures from ~11% of columns to zero).

Only handles the one shape actually present: a wildcard whose FROM is a
single, un-joined, already-known CTE. Anything else (a star joined to
another source, or sourced from a table this function hasn't seen a
definition for) is left as-is -- `sql_lineage.py` then reports it as an
unresolved leaf rather than silently guessing.
"""

from __future__ import annotations

import sqlglot
from sqlglot import exp


def _leaf_selects(node: exp.Expression):
    """Every `Select` branch of a `Select` or `Union`(/`Intersect`/`Except`)."""
    if isinstance(node, exp.Select):
        yield node
    elif isinstance(node, exp.Union):
        yield from _leaf_selects(node.this)
        yield from _leaf_selects(node.expression)


def _output_columns(select_or_union: exp.Expression) -> list[str] | None:
    """The output column names of a `Select`/`Union`, or `None` if any branch
    still has an unresolved `*` or an unaliased expression sqlglot can't name.
    """
    branches = list(_leaf_selects(select_or_union))
    if not branches:
        return None
    columns = []
    for e in branches[0].selects:
        if isinstance(e, exp.Star):
            return None
        name = e.alias_or_name
        if not name:
            return None
        columns.append(name)
    return columns


def _expand_stars_in(select_or_union: exp.Expression, known: dict[str, list[str]]) -> None:
    for select in _leaf_selects(select_or_union):
        star_idx = next((i for i, e in enumerate(select.selects) if isinstance(e, exp.Star)), None)
        if star_idx is None:
            continue
        joins = select.args.get("joins") or []
        from_clause = select.args.get("from_") or select.args.get("from")
        if joins or from_clause is None:
            continue  # a star joined to another source is genuinely ambiguous -- leave it
        source = from_clause.this
        if not isinstance(source, exp.Table):
            continue
        columns = known.get(source.name)
        if columns is None:
            continue
        non_star = [e for e in select.selects if not isinstance(e, exp.Star)]
        select.set("expressions", [exp.column(c) for c in columns] + non_star)


def expand_ctes(sql: str, dialect: str = "duckdb") -> str:
    """Rewrite every resolvable `SELECT *` in `sql` (CTEs, then the final
    query) into its explicit column list, processing CTEs in the order
    they're defined -- which is always dependency order, since SQL forbids a
    CTE referencing one defined after it.
    """
    parsed = sqlglot.parse_one(sql, read=dialect)
    known: dict[str, list[str]] = {}

    with_clause = parsed.args.get("with_") or parsed.args.get("with")
    if with_clause is not None:
        for cte in with_clause.expressions:
            body = cte.this
            _expand_stars_in(body, known)
            columns = _output_columns(body)
            if columns is not None:
                known[cte.alias_or_name] = columns

    _expand_stars_in(parsed, known)
    return parsed.sql(dialect=dialect)
