"""Lineage: metric -> semantic registry entry -> physical fact/dim column(s).

Every metric in `bramvel_platform/semantic/registry/*.yaml` already states its
own SQL in terms of `core.<table>` columns (ADR-008: the registry is the one
place a metric's implementation lives) — this module doesn't invent a new
mapping, it reads the one the registry already carries into a shape the
catalog can display and `drift.py` can compare against.

Three metric shapes need three different extraction strategies:
  base / ratio  columns come straight off each `Term.expression` (already a
                SQL fragment referencing exactly one fact table).
  alias         no SQL of its own — lineage is the aliased metric's lineage.
  computed      no declarative terms at all; the SQL lives inside an
                `engine.computed` Python function as string literals. Column
                references are extracted from those string literals only
                (not the surrounding Python), so a local variable or CTE
                alias that happens to look like a column name isn't mistaken
                for a physical one — an approximation (there is no real SQL
                parser here), not a guarantee of zero noise.
  blocked       has no implementation to trace a column to at all — reported
                as such rather than silently returning an empty-but-"resolved"
                lineage.
"""

from __future__ import annotations

import inspect
import re
from dataclasses import dataclass

from bramvel_platform.semantic.engine import computed as computed_module
from bramvel_platform.semantic.engine.registry import Metric, Term

_COLUMN_TOKEN = re.compile(r"\b[a-z][a-z0-9]*_[a-z0-9_]*\b")
_CORE_TABLE = re.compile(r"\bcore\.(\w+)\b")
_STRING_LITERAL = re.compile(
    r'f?"""(.*?)"""|f?\'\'\'(.*?)\'\'\'|f?"([^"\n]*)"|f?\'([^\'\n]*)\'', re.DOTALL
)
_INTERPOLATION = re.compile(r"\{[^{}]*\}")

BLOCKED = "blocked"
ALIAS = "alias"
COMPUTED = "computed"
SQL = "sql"


@dataclass(frozen=True)
class ColumnRef:
    table: str
    column: str


@dataclass(frozen=True)
class Lineage:
    metric_name: str
    kind: str  # "blocked" | "alias" | "computed" | "sql"
    columns: tuple[ColumnRef, ...]
    computed_function: str | None = None
    blocked_reason: str | None = None


def _columns_from_terms(terms: tuple[Term, ...]) -> set[ColumnRef]:
    refs: set[ColumnRef] = set()
    for term in terms:
        for match in _COLUMN_TOKEN.finditer(term.expression):
            refs.add(ColumnRef(table=term.fact, column=match.group(0)))
    return refs


def _string_literal_fragments(source: str) -> list[str]:
    fragments = []
    for match in _STRING_LITERAL.finditer(source):
        fragments.append(next(g for g in match.groups() if g is not None))
    return fragments


_CALL = re.compile(r"\b([a-zA-Z_][a-zA-Z0-9_]*)\s*\(")


def _columns_from_source(source: str) -> set[ColumnRef]:
    """Many of these functions build one query across several separate
    string literals (a SELECT-list fragment, a WHERE-clause fragment, and
    finally an f-string that stitches them together around the one `FROM
    core.<table>` that names where they all belong) — so a column token and
    the table it belongs to often aren't in the same literal at all. When
    the whole function only ever mentions one distinct table, that ambiguity
    doesn't matter: every column token found anywhere in the function is
    unambiguously that table's. Only when a function genuinely touches more
    than one table does per-fragment nearest-distance attribution apply.
    """
    fragments = []
    for fragment in _string_literal_fragments(source):
        fragment = _INTERPOLATION.sub(" ", fragment)  # drop {python_expr} interpolations
        tables = [(m.start(), m.group(1)) for m in _CORE_TABLE.finditer(fragment)]
        fragments.append((fragment, tables))

    distinct_tables = {t for _, tables in fragments for _, t in tables}

    refs: set[ColumnRef] = set()
    if len(distinct_tables) == 1:
        (only_table,) = distinct_tables
        for fragment, _tables in fragments:
            for match in _COLUMN_TOKEN.finditer(fragment):
                token = match.group(0)
                if token == only_table:
                    continue
                refs.add(ColumnRef(table=only_table, column=token))
        return refs

    for fragment, tables in fragments:
        if not tables:
            continue
        table_names = {t for _, t in tables}
        for match in _COLUMN_TOKEN.finditer(fragment):
            token = match.group(0)
            if token in table_names:
                continue  # matched the table name itself, not a column
            nearest_table = min(tables, key=lambda t: abs(t[0] - match.start()))[1]
            refs.add(ColumnRef(table=nearest_table, column=token))
    return refs


def _columns_from_computed(function_name: str, _seen: set[str] | None = None) -> set[ColumnRef]:
    """Each fact/dim a computed function reads is named once, in a `FROM
    core.<table>` / `JOIN core.<table>` clause, close to the column
    references that belong to it — there's no real SQL parser here, so each
    column-like token is attributed to whichever `core.<table>` mention sits
    nearest to it (by character distance) within the same string literal,
    rather than to every table the function happens to touch. This is an
    approximation: a CTE alias that happens to look like a column name (e.g.
    `gross_profit`) can still be swept up, and a token equidistant between
    two tables can land on the wrong one. Docstrings and other string
    literals that don't mention a table at all are skipped entirely.

    Several metrics (`active_customers`, `sales_growth_pct`, `inventory_turnover`,
    ...) hold no SQL of their own — they delegate to a shared private helper
    (`_active_customers_key_set`, `_net_sales_by_group`, ...) or to another
    public computed function (`days_of_inventory` calls `inventory_turnover`).
    Every name the function calls that is itself defined in `engine.computed`
    is followed recursively so lineage doesn't stop at an empty function body.
    """
    seen = _seen if _seen is not None else set()
    if function_name in seen:
        return set()
    seen.add(function_name)

    fn = getattr(computed_module, function_name)
    source = inspect.getsource(fn)
    refs = _columns_from_source(source)

    called = {name for name in _CALL.findall(source) if _is_local_function(name)}
    for name in called - {function_name}:
        refs |= _columns_from_computed(name, seen)
    return refs


def _is_local_function(name: str) -> bool:
    obj = getattr(computed_module, name, None)
    return inspect.isfunction(obj) and obj.__module__ == computed_module.__name__


def resolve_lineage(
    name: str, registry: dict[str, Metric], _visiting: frozenset[str] = frozenset()
) -> Lineage:
    metric = registry[name]

    if metric.status == "blocked":
        return Lineage(
            metric_name=name, kind=BLOCKED, columns=(), blocked_reason=metric.blocked_reason
        )

    if metric.type == "alias":
        if name in _visiting:
            raise ValueError(f"Circular alias chain reaches {name!r} again")
        target = resolve_lineage(metric.alias_of, registry, _visiting | {name})
        return Lineage(
            metric_name=name,
            kind=ALIAS,
            columns=target.columns,
            computed_function=target.computed_function,
        )

    if metric.type == "computed":
        columns = tuple(
            sorted(_columns_from_computed(metric.computed), key=lambda c: (c.table, c.column))
        )
        return Lineage(
            metric_name=name,
            kind=COMPUTED,
            columns=columns,
            computed_function=f"bramvel_platform.semantic.engine.computed.{metric.computed}",
        )

    all_terms = metric.terms if metric.type == "base" else (*metric.numerator, *metric.denominator)
    columns = tuple(sorted(_columns_from_terms(all_terms), key=lambda c: (c.table, c.column)))
    return Lineage(metric_name=name, kind=SQL, columns=columns)


def resolve_all(registry: dict[str, Metric]) -> dict[str, Lineage]:
    return {name: resolve_lineage(name, registry) for name in registry}
