"""SQL-based scoring for each of the seven quality dimensions.

Each function returns a score in [0, 100] (or None when the dimension does
not structurally apply to a table — e.g. referential integrity for a
dimension table with no foreign keys — which the caller treats as a trivial
pass). Percent-based raw measurements (null rate, duplicate rate, variance %)
are converted to a 0-100 score so every dimension shares one threshold model
(thresholds.py).

`cutoff` reconstructs history for the 12-week trend: an integer yyyymmdd for
fact tables (filtered on their date_key-shaped column) or a `date` for Type 2
dimensions (filtered on valid_from — a cumulative "loaded by this date" view,
not a point-in-time is_current replay; see EATP-006's README for why that
simplification is the right level of effort here). `cutoff=None` means score
the table as it stands today.
"""

import datetime as dt

import duckdb

from .tables import RECONCILIATION_CHECKS, TableConfig


def _where(cfg: TableConfig, cutoff) -> str:
    if cutoff is None or cfg.as_of_column is None:
        return ""
    if isinstance(cutoff, dt.date):
        return f"where {cfg.as_of_column} <= DATE '{cutoff.isoformat()}'"
    return f"where {cfg.as_of_column} <= {int(cutoff)}"


def row_count(con: duckdb.DuckDBPyConnection, schema: str, cfg: TableConfig, cutoff) -> int:
    where = _where(cfg, cutoff)
    return con.sql(f"select count(*) from {schema}.{cfg.name} {where}").fetchone()[0]


def completeness(con: duckdb.DuckDBPyConnection, schema: str, cfg: TableConfig, cutoff) -> float:
    if not cfg.required_not_null:
        return 100.0
    where = _where(cfg, cutoff)
    null_exprs = " + ".join(
        f"(case when {c} is null then 1 else 0 end)" for c in cfg.required_not_null
    )
    sql = f"select count(*), sum({null_exprs}) from {schema}.{cfg.name} {where}"
    n, nulls = con.sql(sql).fetchone()
    if not n:
        return 100.0
    nulls = nulls or 0
    return 100.0 * (1 - nulls / (n * len(cfg.required_not_null)))


def uniqueness(con: duckdb.DuckDBPyConnection, schema: str, cfg: TableConfig, cutoff) -> float:
    where = _where(cfg, cutoff)
    key = cfg.surrogate_key
    n, distinct_n = con.sql(
        f"select count(*), count(distinct {key}) from {schema}.{cfg.name} {where}"
    ).fetchone()
    if not n:
        return 100.0
    surrogate_score = 100.0 * (distinct_n / n)

    if cfg.scd_type == 2 and cutoff is None and cfg.natural_key:
        bad = con.sql(
            f"""
            select count(*)
            from (
                select {cfg.natural_key}
                from {schema}.{cfg.name}
                group by {cfg.natural_key}
                having sum(case when is_current then 1 else 0 end) > 1
            )
            """
        ).fetchone()[0]
        total_keys = con.sql(
            f"select count(distinct {cfg.natural_key}) from {schema}.{cfg.name}"
        ).fetchone()[0]
        natural_key_score = 100.0 * (1 - bad / total_keys) if total_keys else 100.0
        return (surrogate_score + natural_key_score) / 2

    return surrogate_score


def validity(con: duckdb.DuckDBPyConnection, schema: str, cfg: TableConfig, cutoff) -> float | None:
    checks: list[str] = []
    for col, values in cfg.enum_checks.items():
        values_sql = ", ".join(f"'{v}'" for v in values)
        checks.append(
            f"sum(case when {col} is not null and cast({col} as varchar) not in ({values_sql}) "
            f"then 1 else 0 end)"
        )
    for col, (lo, hi) in cfg.range_checks.items():
        conds = []
        if lo is not None:
            conds.append(f"{col} < {lo}")
        if hi is not None:
            conds.append(f"{col} > {hi}")
        cond_sql = " or ".join(conds)
        checks.append(f"sum(case when {col} is not null and ({cond_sql}) then 1 else 0 end)")

    if not checks:
        return None

    where = _where(cfg, cutoff)
    sql = f"select count(*), {', '.join(checks)} from {schema}.{cfg.name} {where}"
    row = con.sql(sql).fetchone()
    n, fail_counts = row[0], row[1:]
    if not n:
        return 100.0
    total_checks = n * len(checks)
    total_fails = sum(f or 0 for f in fail_counts)
    return 100.0 * (1 - total_fails / total_checks)


def referential_integrity(
    con: duckdb.DuckDBPyConnection, schema: str, cfg: TableConfig, cutoff
) -> float | None:
    if not cfg.fk_checks:
        return None
    where = _where(cfg, cutoff)
    exprs = [f"sum(case when {col} = -1 then 1 else 0 end)" for col in cfg.fk_checks]
    sql = f"select count(*), {', '.join(exprs)} from {schema}.{cfg.name} {where}"
    row = con.sql(sql).fetchone()
    n, fail_counts = row[0], row[1:]
    if not n:
        return 100.0
    total_checks = n * len(cfg.fk_checks)
    total_fails = sum(f or 0 for f in fail_counts)
    return 100.0 * (1 - total_fails / total_checks)


def referential_integrity_breakdown(
    con: duckdb.DuckDBPyConnection, schema: str, cfg: TableConfig
) -> dict[str, float]:
    """Per-FK-column -1 (unresolved) rate, current table only — used to attribute
    a referential_integrity breach to specific columns for the issue log."""
    if not cfg.fk_checks:
        return {}
    n = con.sql(f"select count(*) from {schema}.{cfg.name}").fetchone()[0]
    if not n:
        return {}
    breakdown = {}
    for col in cfg.fk_checks:
        fails = con.sql(f"select count(*) from {schema}.{cfg.name} where {col} = -1").fetchone()[0]
        if fails:
            breakdown[col] = 100.0 * fails / n
    return breakdown


def _reconciliation_variance_pct(
    con: duckdb.DuckDBPyConnection, schema: str, table: str
) -> float | None:
    check = RECONCILIATION_CHECKS.get(table)
    if not check:
        return None
    if "stg_table" in check:
        a = con.sql(f"select {check['stg_expr']} from stg.{check['stg_table']}").fetchone()[0]
    else:
        a = con.sql(
            f"select {check['compare_expr']} from {schema}.{check['compare_table']}"
        ).fetchone()[0]
    b = con.sql(f"select {check['core_expr']} from {schema}.{table}").fetchone()[0]
    if not a:
        return 0.0
    return 100.0 * abs(a - b) / abs(a)


def consistency(con: duckdb.DuckDBPyConnection, schema: str, cfg: TableConfig) -> float | None:
    check = RECONCILIATION_CHECKS.get(cfg.name)
    if not check or check["dimension"] != "consistency":
        return None
    variance_pct = _reconciliation_variance_pct(con, schema, cfg.name)
    # thresholds.py's fail_below is 100 - <tolerance_pct>, so the score scale
    # is deliberately "100 minus the raw variance percentage" — keeps every
    # dimension's score directly comparable against the same threshold model.
    return max(0.0, 100.0 - variance_pct)


def accuracy(con: duckdb.DuckDBPyConnection, schema: str, cfg: TableConfig) -> float | None:
    check = RECONCILIATION_CHECKS.get(cfg.name)
    if not check or check["dimension"] != "accuracy":
        return None
    variance_pct = _reconciliation_variance_pct(con, schema, cfg.name)
    return max(0.0, 100.0 - variance_pct)


def timeliness_score(hours_since_load: float, warn_hours: float = 26.0) -> float:
    if hours_since_load <= warn_hours:
        return 100.0
    # Linear decay to 0 at 2x the warn threshold — timeliness only ever warns
    # per data-quality.md, so this is a graded severity signal, not a gate.
    return max(0.0, 100.0 * (1 - (hours_since_load - warn_hours) / warn_hours))
