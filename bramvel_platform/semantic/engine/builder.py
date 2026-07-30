"""Resolves a metric + dimensions + filters into a single SQL query against
the `core` schema — the heart of the semantic layer (ADR-008).

Design, in one paragraph: every metric's terms are aggregated fresh, from
fact-table rows, at whatever grain the caller asks for. A "base" metric sums
its (possibly signed, possibly multi-fact) terms. A "ratio" metric aggregates
its numerator terms and its denominator terms independently — each at the
requested grain — and only divides once both are aggregated. That is what
makes Gross Margin % correct at line, store, country and total level alike:
there is no pre-computed ratio anywhere to average by mistake, because ratios
are never stored (kpi-catalog Rule 1) and never averaged here either.

Semi-additive metrics (stock levels, headcount) are resolved by narrowing to
the latest snapshot date_key per group before aggregating — never by summing
across dates. A caller that explicitly asks to sum a semi-additive metric
across time is refused outright, before any SQL is built.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from bramvel_platform.semantic.engine.registry import DimJoin, Metric, Term
from bramvel_platform.semantic.engine.schema import (
    DIMENSION_TABLES,
    FACT_DIMENSIONS,
    dim_key_column,
)


class UnknownMetricError(Exception):
    pass


class MetricNotAvailableError(Exception):
    """Raised for a metric marked status: blocked in the registry."""


class UnknownDimensionError(Exception):
    pass


class SemiAdditiveError(Exception):
    """Raised when a caller asks to sum a semi-additive metric across time."""


@dataclass(frozen=True)
class QueryRequest:
    metric: str
    dimensions: list[str] = field(default_factory=list)  # e.g. ["store.country_code"]
    filters: dict[str, object] = field(default_factory=dict)
    period_start: str | None = None  # ISO date, inclusive
    period_end: str | None = None  # ISO date, inclusive
    time_semantics: str | None = None  # None (safe default) | "latest" | "sum"


def _date_key(iso_date: str) -> int:
    return int(iso_date.replace("-", ""))


def _split_dim_column(spec: str) -> tuple[str, str]:
    if "." not in spec:
        raise UnknownDimensionError(f"Dimension spec must be '<dim>.<column>', got {spec!r}")
    dim, column = spec.split(".", 1)
    if dim not in DIMENSION_TABLES:
        raise UnknownDimensionError(f"Unknown dimension {dim!r}")
    return dim, column


def _dims_available_on_fact(fact: str, requires_dims: tuple[DimJoin, ...]) -> dict[str, str]:
    """dim short name -> alias usable in SQL for this fact, combining the
    fact's default FK map with any metric-declared requires_dims (which use
    their own alias, for role-played dimensions like order_date/receipt_date).
    """
    available = dict(FACT_DIMENSIONS.get(fact, {}))
    aliases = {dim: dim for dim in available}
    for rd in requires_dims:
        available[rd.alias] = rd.fk
        aliases[rd.alias] = rd.alias
    return aliases


def _fact_ctes_for_terms(
    terms: tuple[Term, ...],
    dimensions: list[str],
    filters: dict[str, object],
    period_start: str | None,
    period_end: str | None,
    requires_dims: tuple[DimJoin, ...],
    time_semantics: str | None,
    semi_additive: bool,
) -> tuple[list[str], dict[int, str]]:
    """Builds one CTE per distinct fact table referenced by `terms`.

    Returns (list of CTE SQL blocks, {id(term): column alias}). Keying by
    object identity (not a per-fact position) matters: numerator and
    denominator terms on a ratio metric are combined by separate later calls,
    each over its own subset of `terms` — a position-based offset would reset
    per call and silently reuse the wrong column when numerator and
    denominator share a fact table.
    """
    by_fact: dict[str, list[tuple[int, Term]]] = {}
    for i, term in enumerate(terms):
        by_fact.setdefault(term.fact, []).append((i, term))

    ctes: list[str] = []
    term_columns: dict[int, str] = {}

    for fact, indexed_terms in by_fact.items():
        needs_latest = any(t.snapshot == "latest" for _, t in indexed_terms)
        if semi_additive and time_semantics == "sum":
            raise SemiAdditiveError(
                f"Metric on {fact} is semi-additive and cannot be summed across time "
                "(time_semantics='sum' was requested explicitly). Omit time_semantics "
                "or pass 'latest' to take the latest snapshot per group."
            )

        aliases = _dims_available_on_fact(fact, requires_dims)
        joins: list[str] = []
        joined_aliases: set[str] = set()

        def ensure_join(
            dim: str, fact=fact, aliases=aliases, joins=joins, joined_aliases=joined_aliases
        ) -> str:
            alias = aliases.get(dim)
            if alias is None:
                raise UnknownDimensionError(f"Dimension {dim!r} is not available on {fact!r}")
            if alias not in joined_aliases:
                matching_rd = next((rd for rd in requires_dims if rd.alias == alias), None)
                if matching_rd is not None:
                    fk_column, dim_table = matching_rd.fk, matching_rd.dim
                else:
                    fk_column, dim_table = FACT_DIMENSIONS[fact][dim], DIMENSION_TABLES[dim]
                dim_pk = dim_key_column(dim_table.removeprefix("dim_"))
                joins.append(
                    f"LEFT JOIN core.{dim_table} AS {alias} ON f.{fk_column} = {alias}.{dim_pk}"
                )
                joined_aliases.add(alias)
            return alias

        group_cols: list[str] = []
        group_exprs: list[str] = []
        for spec in dimensions:
            dim, column = _split_dim_column(spec)
            alias = ensure_join(dim)
            col_alias = f"{dim}_{column}"
            group_cols.append(col_alias)
            group_exprs.append(f"{alias}.{column} AS {col_alias}")

        # Any "<alias>.<column>" referenced inside a term expression (e.g.
        # "employee.valid_from") must be joined and selected out under a flat
        # name in the base query — a table-qualified reference does not
        # survive the derived-table nesting below (the "src" wrapper, and the
        # latest-snapshot window step), so every term expression is rewritten
        # to use the flat name instead.
        extra_select_exprs: list[str] = []
        flat_selected: set[str] = set(group_cols)
        rewritten_terms: dict[int, str] = {}
        for i, term in indexed_terms:
            expression = term.expression
            for alias in sorted(aliases.values(), key=len, reverse=True):
                for column in set(re.findall(rf"\b{re.escape(alias)}\.(\w+)\b", expression)):
                    dim = next(d for d, a in aliases.items() if a == alias)
                    ensure_join(dim)
                    flat_name = f"{alias}_{column}"
                    if flat_name not in flat_selected:
                        extra_select_exprs.append(f"{alias}.{column} AS {flat_name}")
                        flat_selected.add(flat_name)
                    expression = re.sub(
                        rf"\b{re.escape(alias)}\.{re.escape(column)}\b", flat_name, expression
                    )
            rewritten_terms[i] = expression

        where_clauses: list[str] = []
        date_fk = FACT_DIMENSIONS.get(fact, {}).get("date")
        if date_fk and (period_start or period_end):
            if period_start:
                where_clauses.append(f"f.{date_fk} >= {_date_key(period_start)}")
            if period_end:
                where_clauses.append(f"f.{date_fk} <= {_date_key(period_end)}")
        for key, value in filters.items():
            if "." in key:
                dim, column = _split_dim_column(key)
                if dim not in aliases:
                    continue  # filter doesn't apply to this fact
                alias = ensure_join(dim)
                column_ref = f"{alias}.{column}"
            else:
                column_ref = f"f.{key}"
            if isinstance(value, dict):
                if "gte" in value:
                    where_clauses.append(f"{column_ref} >= {value['gte']!r}")
                if "lte" in value:
                    where_clauses.append(f"{column_ref} <= {value['lte']!r}")
            else:
                where_clauses.append(f"{column_ref} = {value!r}")

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
        join_sql = "\n            ".join(joins)
        base_select = ", ".join(["f.*", *group_exprs, *extra_select_exprs])
        base_query = f"""
            SELECT {base_select}
            FROM core.{fact} AS f
            {join_sql}
            {where_sql}
        """

        if needs_latest:
            date_col = FACT_DIMENSIONS.get(fact, {}).get("date", "date_key")
            partition = f"PARTITION BY {', '.join(group_cols)}" if group_cols else ""
            source = f"""
                SELECT *, MAX({date_col}) OVER ({partition}) AS _latest_date_key
                FROM ({base_query}) AS filtered
            """
            filtered_source = f"SELECT * FROM ({source}) AS w WHERE {date_col} = _latest_date_key"
        else:
            filtered_source = base_query

        select_terms = []
        for i, term in indexed_terms:
            col_name = f"term_{i}"
            select_terms.append(f"{rewritten_terms[i]} AS {col_name}")
            term_columns[id(term)] = col_name

        group_by_sql = f"GROUP BY {', '.join(group_cols)}" if group_cols else ""
        select_cols = (
            ", ".join([*group_cols, *select_terms]) if group_cols else ", ".join(select_terms)
        )
        cte_name = f"agg_{fact}"
        ctes.append(
            f"{cte_name} AS (\n"
            f"    SELECT {select_cols}\n"
            f"    FROM ({filtered_source}) AS src\n"
            f"    {group_by_sql}\n"
            f")"
        )

    return ctes, term_columns


def _combine_terms(terms: tuple[Term, ...], term_columns: dict[int, str]) -> str:
    """SQL expression combining every term (across possibly several fact CTEs)
    with its sign, COALESCING missing rows (from an outer join) to zero.
    """
    parts = []
    for term in terms:
        col = term_columns[id(term)]
        sign = "-" if term.sign == "-" else "+"
        parts.append(f"{sign} COALESCE(agg_{term.fact}.{col}, 0)")
    expr = " ".join(parts)
    return expr[1:].strip() if expr.startswith("+") else expr


def _join_ctes(ctes_facts: list[str], dimensions: list[str]) -> str:
    """FULL OUTER JOINs every per-fact CTE together on the requested GROUP BY
    columns, so a metric combining terms from several fact tables (e.g.
    Return Rate %, Sell-Through %) still returns one row per group.
    """
    group_cols = [f"{d.split('.', 1)[0]}_{d.split('.', 1)[1]}" for d in dimensions]
    if len(ctes_facts) == 1:
        return f"agg_{ctes_facts[0]}"
    first, *rest = ctes_facts
    sql = f"agg_{first}"
    for fact in rest:
        if group_cols:
            on_clause = " AND ".join(f"agg_{first}.{c} = agg_{fact}.{c}" for c in group_cols)
            sql = f"({sql} FULL OUTER JOIN agg_{fact} ON {on_clause})"
        else:
            sql = f"({sql} CROSS JOIN agg_{fact})"
    return sql


def build_sql(metric: Metric, request: QueryRequest) -> str:
    if not metric.is_available:
        raise MetricNotAvailableError(
            f"Metric {metric.name!r} is not available: {metric.blocked_reason}"
        )
    if metric.type not in ("base", "ratio"):
        raise ValueError(f"build_sql only handles base/ratio metrics, got {metric.type!r}")

    all_terms = metric.terms if metric.type == "base" else (*metric.numerator, *metric.denominator)
    ctes, term_columns = _fact_ctes_for_terms(
        all_terms,
        request.dimensions,
        request.filters,
        request.period_start,
        request.period_end,
        metric.requires_dims,
        request.time_semantics,
        metric.semi_additive,
    )
    facts_in_order = list(dict.fromkeys(t.fact for t in all_terms))
    from_sql = _join_ctes(facts_in_order, request.dimensions)

    select_dims = []
    for spec in request.dimensions:
        dim, column = _split_dim_column(spec)
        col_alias = f"{dim}_{column}"
        select_dims.append(
            f"COALESCE({', '.join(f'agg_{f}.{col_alias}' for f in facts_in_order)}) AS {col_alias}"
        )

    if metric.type == "base":
        value_expr = _combine_terms(metric.terms, term_columns)
    else:
        num_expr = _combine_terms(metric.numerator, term_columns)
        den_expr = _combine_terms(metric.denominator, term_columns)
        value_expr = f"({num_expr}) / NULLIF(({den_expr}), 0)"

    select_cols = ", ".join([*select_dims, f"{value_expr} AS {metric.name}"])
    ctes_sql = ",\n".join(ctes)
    return f"WITH {ctes_sql}\nSELECT {select_cols}\nFROM {from_sql}"
