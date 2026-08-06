"""Metrics that don't reduce to a single grouped SUM/ratio query: period-over-
period comparisons, snapshot-diffing, top-N concentration and per-customer
listings. Each function's docstring repeats the exact kpi-catalog formula it
implements.

Every function has signature (con, request, registry) -> list[dict], the
same shape resolver.resolve() returns for base/ratio metrics.
"""

from __future__ import annotations

from datetime import date, timedelta

import duckdb

from bramvel_platform.semantic.engine.builder import QueryRequest, UnknownDimensionError
from bramvel_platform.semantic.engine.schema import (
    DIMENSION_TABLES,
    FACT_DIMENSIONS,
    dim_key_column,
)


def _date_key(d: date) -> int:
    return int(d.strftime("%Y%m%d"))


def _parse(iso_date: str) -> date:
    return date.fromisoformat(iso_date)


def _shift_years(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # Feb 29 on a non-leap target year
        return d.replace(year=d.year + years, day=28)


def _dim_joins(fact: str, dimensions: list[str]) -> tuple[str, list[str], list[str]]:
    """(join SQL, GROUP BY column aliases, SELECT dimension expressions) for
    plain "<dim>.<column>" GROUP BY dimensions on a single fact.
    """
    available = FACT_DIMENSIONS.get(fact, {})
    joins, group_cols, select_exprs = [], [], []
    for spec in dimensions:
        dim, column = spec.split(".", 1)
        fk = available.get(dim)
        if fk is None:
            continue
        table = DIMENSION_TABLES[dim]
        pk = dim_key_column(table.removeprefix("dim_"))
        joins.append(f"LEFT JOIN core.{table} AS {dim} ON f.{fk} = {dim}.{pk}")
        col_alias = f"{dim}_{column}"
        group_cols.append(col_alias)
        select_exprs.append(f"{dim}.{column} AS {col_alias}")
    return "\n".join(joins), group_cols, select_exprs


def _rows(con: duckdb.DuckDBPyConnection, sql: str) -> list[dict]:
    # See resolver.py's `resolve()`: `con` is shared across concurrent request
    # threads, so query on a fresh `con.cursor()` rather than `con` itself --
    # otherwise a concurrent query on the same connection can overwrite this
    # one's result between the `.description` and `.fetchall()` reads below.
    cur = con.cursor().execute(sql)
    columns = [d[0] for d in cur.description]
    return [dict(zip(columns, row, strict=True)) for row in cur.fetchall()]


def _net_sales_by_group(
    con: duckdb.DuckDBPyConnection,
    dimensions: list[str],
    start_key: int,
    end_key: int,
    extra_where: str = "",
) -> dict[tuple, float]:
    join_sql, group_cols, select_exprs = _dim_joins("fact_sales_line", dimensions)
    select_cols = ", ".join([*select_exprs, "SUM(net_sales_amount_eur) AS net_sales"])
    group_by = f"GROUP BY {', '.join(group_cols)}" if group_cols else ""
    where = f"WHERE f.date_key BETWEEN {start_key} AND {end_key} {extra_where}"
    sql = f"SELECT {select_cols} FROM core.fact_sales_line AS f {join_sql} {where} {group_by}"
    result = {}
    for row in _rows(con, sql):
        key = tuple(row[c] for c in group_cols)
        result[key] = row["net_sales"] or 0.0
    return result, group_cols


def sales_growth_pct(
    con: duckdb.DuckDBPyConnection, request: QueryRequest, registry: dict
) -> list[dict]:
    """(Net Sales - Net Sales PY) / NULLIF(Net Sales PY, 0). PY = same period, previous year."""
    start, end = _parse(request.period_start), _parse(request.period_end)
    py_start, py_end = _shift_years(start, -1), _shift_years(end, -1)

    current, group_cols = _net_sales_by_group(
        con, request.dimensions, _date_key(start), _date_key(end)
    )
    prior, _ = _net_sales_by_group(con, request.dimensions, _date_key(py_start), _date_key(py_end))

    rows = []
    for key in set(current) | set(prior):
        cur_val = current.get(key, 0.0)
        py_val = prior.get(key, 0.0)
        growth = (cur_val - py_val) / py_val if py_val else None
        row = dict(zip(group_cols, key, strict=True))
        row["sales_growth_pct"] = growth
        rows.append(row)
    return rows


def like_for_like_sales_pct(
    con: duckdb.DuckDBPyConnection, request: QueryRequest, registry: dict
) -> list[dict]:
    """Sales Growth %, restricted to stores open >= 365 days at period start
    with no format change between the two periods (dim_store SCD2 version
    stable across both dates).
    """
    start = _parse(request.period_start)
    threshold = start - timedelta(days=365)
    eligible_sql = f"""
        SELECT DISTINCT s1.store_key
        FROM core.dim_store AS s1
        WHERE s1.opened_date <= DATE '{threshold.isoformat()}'
        AND s1.valid_from <= DATE '{start.isoformat()}'
        AND s1.valid_to > DATE '{start.isoformat()}'
        AND EXISTS (
            SELECT 1 FROM core.dim_store AS s2
            WHERE s2.store_id = s1.store_id
            AND s2.store_format = s1.store_format
            AND s2.valid_from <= DATE '{_parse(request.period_end).isoformat()}'
            AND s2.valid_to > DATE '{_parse(request.period_end).isoformat()}'
        )
    """
    eligible_stores = {row["store_key"] for row in _rows(con, eligible_sql)}
    if not eligible_stores:
        return []

    dimensions = (
        request.dimensions
        if "store.store_key" in request.dimensions
        else [*request.dimensions, "store.store_key"]
    )
    store_filter = f"AND store.store_key IN ({','.join(str(k) for k in eligible_stores)})"

    start_d, end_d = _parse(request.period_start), _parse(request.period_end)
    py_start, py_end = _shift_years(start_d, -1), _shift_years(end_d, -1)
    current, group_cols = _net_sales_by_group(
        con, dimensions, _date_key(start_d), _date_key(end_d), store_filter
    )
    prior, _ = _net_sales_by_group(
        con, dimensions, _date_key(py_start), _date_key(py_end), store_filter
    )

    rows = []
    for key in set(current) | set(prior):
        cur_val, py_val = current.get(key, 0.0), prior.get(key, 0.0)
        growth = (cur_val - py_val) / py_val if py_val else None
        row = dict(zip(group_cols, key, strict=True))
        row["like_for_like_sales_pct"] = growth
        rows.append(row)
    return rows


def average_inventory_value(
    con: duckdb.DuckDBPyConnection, request: QueryRequest, registry: dict
) -> list[dict]:
    """AVG(Inventory Value) across snapshots in period — averaged across
    snapshot dates, not row-wise across SKU-locations.
    """
    join_sql, group_cols, select_exprs = _dim_joins("fact_inventory_snapshot", request.dimensions)
    start_key = _date_key(_parse(request.period_start))
    end_key = _date_key(_parse(request.period_end))
    per_snapshot_cols = ", ".join(
        [*select_exprs, "f.date_key", "SUM(f.on_hand_value_eur) AS snapshot_value"]
    )
    per_snapshot_group = ", ".join([*group_cols, "f.date_key"])
    sql = f"""
        WITH per_snapshot AS (
            SELECT {per_snapshot_cols}
            FROM core.fact_inventory_snapshot AS f
            {join_sql}
            WHERE f.date_key BETWEEN {start_key} AND {end_key}
            GROUP BY {per_snapshot_group}
        )
        SELECT {", ".join(group_cols) + ", " if group_cols else ""}AVG(snapshot_value) AS average_inventory_value
        FROM per_snapshot
        {f"GROUP BY {', '.join(group_cols)}" if group_cols else ""}
    """
    return _rows(con, sql)


def _cogs_by_group(con, dimensions: list[str], start_key: int, end_key: int) -> dict[tuple, float]:
    join_sql, group_cols, select_exprs = _dim_joins("fact_sales_line", dimensions)
    select_cols = ", ".join([*select_exprs, "SUM(cost_amount_eur) AS cogs"])
    group_by = f"GROUP BY {', '.join(group_cols)}" if group_cols else ""
    sql = f"""
        SELECT {select_cols} FROM core.fact_sales_line AS f {join_sql}
        WHERE f.date_key BETWEEN {start_key} AND {end_key} {group_by}
    """
    return {
        tuple(row[c] for c in group_cols): row["cogs"] or 0.0 for row in _rows(con, sql)
    }, group_cols


def inventory_turnover(
    con: duckdb.DuckDBPyConnection, request: QueryRequest, registry: dict
) -> list[dict]:
    """Cost of Goods Sold / NULLIF(Average Inventory Value, 0), annualised by
    scaling COGS to 365 days.

    Both terms must group by the same dimensions to combine correctly: COGS
    comes from `fact_sales_line`, Average Inventory Value from
    `fact_inventory_snapshot`. `_dim_joins` silently drops any dimension a
    fact doesn't carry (its documented behaviour, relied on elsewhere in
    this file for single-fact metrics) -- here that would desync the two
    sides' GROUP BY columns and either KeyError or, worse, silently merge
    unrelated groups under a coincidentally-matching key. Validated up
    front instead: a dimension missing from either fact is refused
    explicitly, never guessed past.
    """
    for spec in request.dimensions:
        dim, _column = spec.split(".", 1)
        if dim not in FACT_DIMENSIONS.get("fact_inventory_snapshot", {}):
            raise UnknownDimensionError(
                f"Dimension {dim!r} is not available for Inventory Turnover: "
                "fact_inventory_snapshot (the inventory side of the ratio) has no "
                f"{dim} join. Available: "
                f"{sorted(FACT_DIMENSIONS.get('fact_inventory_snapshot', {}))}."
            )

    start, end = _parse(request.period_start), _parse(request.period_end)
    days_in_period = (end - start).days + 1
    inv_rows = average_inventory_value(con, request, registry)
    cogs_by_group, group_cols = _cogs_by_group(
        con, request.dimensions, _date_key(start), _date_key(end)
    )

    rows = []
    for inv_row in inv_rows:
        key = tuple(inv_row[c] for c in group_cols)
        avg_inv = inv_row["average_inventory_value"]
        cogs_annualised = (cogs_by_group.get(key, 0.0)) * (365 / days_in_period)
        turnover = cogs_annualised / avg_inv if avg_inv else None
        row = dict(inv_row)
        del row["average_inventory_value"]
        row["inventory_turnover"] = turnover
        rows.append(row)
    return rows


def days_of_inventory(
    con: duckdb.DuckDBPyConnection, request: QueryRequest, registry: dict
) -> list[dict]:
    """365 / NULLIF(Inventory Turnover, 0)."""
    rows = inventory_turnover(con, request, registry)
    out = []
    for row in rows:
        turnover = row["inventory_turnover"]
        new_row = {k: v for k, v in row.items() if k != "inventory_turnover"}
        new_row["days_of_inventory"] = (365 / turnover) if turnover else None
        out.append(new_row)
    return out


def excess_inventory_value(
    con: duckdb.DuckDBPyConnection, request: QueryRequest, registry: dict
) -> list[dict]:
    """Inventory Value WHERE days_of_supply > 90. days_of_supply is derived
    (not stored) as latest on_hand_quantity / average daily units sold over
    the trailing 90 days ending at the snapshot date, per product-location.
    """
    end = _parse(request.period_end or request.period_start)
    end_key = _date_key(end)
    lookback_key = _date_key(end - timedelta(days=90))
    sql = f"""
        WITH latest_snapshot AS (
            SELECT product_key, store_key, warehouse_key, on_hand_quantity, on_hand_value_eur
            FROM core.fact_inventory_snapshot
            WHERE date_key = (SELECT MAX(date_key) FROM core.fact_inventory_snapshot WHERE date_key <= {end_key})
        ),
        daily_usage AS (
            SELECT product_key, store_key, SUM(sold_quantity) / 90.0 AS avg_daily_units
            FROM core.fact_sales_line
            WHERE date_key BETWEEN {lookback_key} AND {end_key}
            GROUP BY product_key, store_key
        )
        SELECT SUM(ls.on_hand_value_eur) AS excess_inventory_value
        FROM latest_snapshot AS ls
        LEFT JOIN daily_usage AS du ON ls.product_key = du.product_key AND ls.store_key = du.store_key
        WHERE ls.on_hand_quantity / NULLIF(du.avg_daily_units, 0) > 90
    """
    return _rows(con, sql)


def supplier_concentration_pct(
    con: duckdb.DuckDBPyConnection, request: QueryRequest, registry: dict
) -> list[dict]:
    """Purchase Spend for top 10 suppliers / NULLIF(total Purchase Spend, 0)."""
    start_key = _date_key(_parse(request.period_start))
    end_key = _date_key(_parse(request.period_end))
    sql = f"""
        WITH spend_by_supplier AS (
            SELECT supplier_key, SUM(received_amount_eur) AS spend
            FROM core.fact_purchase_order_line
            WHERE order_date_key BETWEEN {start_key} AND {end_key}
            GROUP BY supplier_key
        ),
        ranked AS (
            SELECT spend, ROW_NUMBER() OVER (ORDER BY spend DESC) AS rnk
            FROM spend_by_supplier
        )
        SELECT
            SUM(spend) FILTER (WHERE rnk <= 10) / NULLIF(SUM(spend), 0) AS supplier_concentration_pct
        FROM ranked
    """
    return _rows(con, sql)


def _active_customers_key_set(con, start_key: int, end_key: int) -> set:
    """The set of distinct *customers* (not customer_key rows) active in the
    window. dim_customer is Type 2 on loyalty_tier/registration_channel/
    marketing_consent/is_active (core/dimensions/dim_customer.sql), so a
    single customer's purchases are posted against a different customer_key
    for each version they were active under -- e.g. a loyalty-tier upgrade
    reversions the key mid-history, and 91% of customers (13,656 of 15,000
    at `dev` scale) carry more than one version. Counting DISTINCT
    customer_key directly, as kpi-catalog.md's Active Customers formula
    literally reads, therefore double-counts a real customer whenever their
    tier/channel/consent changed inside the window (a modest ~3% inflation
    for a single 90-day window) -- and for retention_rate_pct, which
    intersects a *current* set against a *prior* set up to a year apart,
    the same-customer-different-key mismatch makes most genuinely-retained
    customers register as churned: verified against the built `dev`
    warehouse, this collapsed 2025 annual retention from a true 78.7% to a
    reported 56.3% (churn overstated by more than 2x, 43.6% vs the true
    21.3%). Found while building EATP-012's CLV model, which derives
    Expected Lifespan from this exact figure. Resolved here by joining
    through dim_customer to customer_id (every real member, not just
    is_current, since a customer's key from any past version must still
    resolve) -- the same identity resolution
    bramvel_platform/transform/models/marts/customer/customer_rfm.sql uses
    for the same reason.
    """
    sql = f"""
        SELECT DISTINCT c.customer_id
        FROM core.fact_sales_transaction AS t
        INNER JOIN core.dim_customer AS c ON t.customer_key = c.customer_key
        WHERE t.date_key BETWEEN {start_key} AND {end_key} AND t.customer_key <> -1
    """
    return {row["customer_id"] for row in _rows(con, sql)}


def active_customers(
    con: duckdb.DuckDBPyConnection, request: QueryRequest, registry: dict
) -> list[dict]:
    """COUNT(DISTINCT customer_key) with a purchase in the last 90 days,
    excluding -1. The 90-day window trails from the query period's end date.
    """
    end = _parse(request.period_end)
    start_key = _date_key(end - timedelta(days=90))
    end_key = _date_key(end)
    return [{"active_customers": len(_active_customers_key_set(con, start_key, end_key))}]


def purchase_frequency(
    con: duckdb.DuckDBPyConnection, request: QueryRequest, registry: dict
) -> list[dict]:
    """Transactions / NULLIF(Active Customers, 0). Identified only."""
    end = _parse(request.period_end)
    start_key = _date_key(end - timedelta(days=90))
    end_key = _date_key(end)
    active = len(_active_customers_key_set(con, start_key, end_key))
    txn_sql = f"""
        SELECT COUNT(DISTINCT sales_transaction_key) AS transactions
        FROM core.fact_sales_line
        WHERE date_key BETWEEN {start_key} AND {end_key} AND customer_key <> -1
    """
    transactions = _rows(con, txn_sql)[0]["transactions"]
    return [{"purchase_frequency": (transactions / active) if active else None}]


def average_customer_value(
    con: duckdb.DuckDBPyConnection, request: QueryRequest, registry: dict
) -> list[dict]:
    """Net Sales identified / NULLIF(Active Customers, 0)."""
    end = _parse(request.period_end)
    start_key = _date_key(end - timedelta(days=90))
    end_key = _date_key(end)
    active = len(_active_customers_key_set(con, start_key, end_key))
    sales_sql = f"""
        SELECT SUM(net_sales_amount_eur) AS net_sales
        FROM core.fact_sales_line
        WHERE date_key BETWEEN {start_key} AND {end_key} AND customer_key <> -1
    """
    net_sales = _rows(con, sales_sql)[0]["net_sales"] or 0.0
    return [{"average_customer_value": (net_sales / active) if active else None}]


def retention_rate_pct(
    con: duckdb.DuckDBPyConnection, request: QueryRequest, registry: dict
) -> list[dict]:
    """Customers active in both period and prior period / customers active in prior period."""
    end = _parse(request.period_end)
    prior_end = _parse(request.period_start) - timedelta(days=1)

    current = _active_customers_key_set(con, _date_key(end - timedelta(days=90)), _date_key(end))
    prior = _active_customers_key_set(
        con, _date_key(prior_end - timedelta(days=90)), _date_key(prior_end)
    )
    retained = current & prior
    return [{"retention_rate_pct": (len(retained) / len(prior)) if prior else None}]


def churn_rate_pct(
    con: duckdb.DuckDBPyConnection, request: QueryRequest, registry: dict
) -> list[dict]:
    """1 - Retention Rate."""
    retention = retention_rate_pct(con, request, registry)[0]["retention_rate_pct"]
    return [{"churn_rate_pct": (1 - retention) if retention is not None else None}]


def recency(con: duckdb.DuckDBPyConnection, request: QueryRequest, registry: dict) -> list[dict]:
    """DATEDIFF('day', last_purchase_date, current_date) per identified customer.

    Two bugs found and fixed here while building EATP-012 (which is the
    first project to actually consume this metric):

    1. Day arithmetic was `{as_of_key} - MAX(d.date_key)` -- subtracting
       INTEGER date_key values formatted as YYYYMMDD, not real dates. That
       is not a day count except within a single calendar month:
       20251231 - 20210101 = 41,130 versus the true 1,825 days, a ~22x
       inflation for any pair spanning a year boundary. Fixed by joining
       dim_date on both sides and subtracting DATE values.
    2. GROUP BY t.customer_key double-reports a single customer as several
       rows when their dim_customer version changed during their purchase
       history (see _active_customers_key_set's docstring for why) --
       resolved the same way, through customer_id.
    """
    as_of = request.period_end or date.today().isoformat()
    as_of_date = _parse(as_of)
    as_of_key = _date_key(as_of_date)
    sql = f"""
        SELECT
            c.customer_id,
            date_diff('day', MAX(d.calendar_date), cast('{as_of_date}' as date)) AS recency_days
        FROM core.fact_sales_transaction AS t
        JOIN core.dim_date AS d ON t.date_key = d.date_key
        JOIN core.dim_customer AS c ON t.customer_key = c.customer_key
        WHERE t.customer_key <> -1 AND t.date_key <= {as_of_key}
        GROUP BY c.customer_id
    """
    return _rows(con, sql)


def turnover_rate_pct(
    con: duckdb.DuckDBPyConnection, request: QueryRequest, registry: dict
) -> list[dict]:
    """Leavers in period / NULLIF(Average Headcount, 0), annualised for
    periods under a year. A leaver is an employee_key present in one monthly
    snapshot but absent from the very next one -- summed over every
    consecutive snapshot pair that falls inside the period (the first pair
    anchored on the last snapshot before the period start, same as a leaver
    on day one of the period).

    Fixed from an earlier version that instead compared the last snapshot
    before the period against the *union* of every snapshot inside it: an
    employee who left in month 6 of a 12-month period was still a member of
    that union (they were present in months 1-5), so they were never counted
    as a leaver at all. Correct only for a single-month period (where
    "the union" and "the last month" are the same set) -- silently wrong for
    anything longer. Not caught earlier because no dashboard had called this
    metric with a multi-month period before EATP-013's FY2025 KPI; verified
    against the built `dev` warehouse: the old query found 2,233 FY2025
    leavers, underselling the true, month-by-month count of 7,716 by more
    than 3x (confirmed independently by
    bramvel_platform/transform/models/marts/hr/hr_turnover_by_department_month.sql,
    which sums to the same 7,716 using this corrected method). Same class of
    bug as the two EATP-012 found and fixed in the customer domain of this
    file -- a shared function nobody had exercised at the relevant grain yet.
    """
    start_key = _date_key(_parse(request.period_start))
    end_key = _date_key(_parse(request.period_end))
    sql = f"""
        WITH period_snapshot_dates AS (
            SELECT DISTINCT date_key FROM core.fact_employee_snapshot
            WHERE date_key BETWEEN {start_key} AND {end_key}
        ),
        prior_boundary AS (
            SELECT MAX(date_key) AS date_key FROM core.fact_employee_snapshot
            WHERE date_key < {start_key}
        ),
        boundary_dates AS (
            SELECT date_key FROM period_snapshot_dates
            UNION
            SELECT date_key FROM prior_boundary WHERE date_key IS NOT NULL
        ),
        ordered_boundaries AS (
            SELECT date_key, LEAD(date_key) OVER (ORDER BY date_key) AS next_date_key
            FROM boundary_dates
        ),
        leavers_by_boundary AS (
            SELECT ob.date_key, COUNT(*) AS leavers
            FROM ordered_boundaries AS ob
            INNER JOIN core.fact_employee_snapshot AS p ON p.date_key = ob.date_key
            LEFT JOIN core.fact_employee_snapshot AS c
                ON c.employee_key = p.employee_key AND c.date_key = ob.next_date_key
            WHERE ob.next_date_key IS NOT NULL AND c.employee_key IS NULL
            GROUP BY ob.date_key
        ),
        headcount_per_snapshot AS (
            SELECT date_key, COUNT(DISTINCT employee_key) AS headcount
            FROM core.fact_employee_snapshot
            WHERE date_key IN (SELECT date_key FROM period_snapshot_dates)
            GROUP BY date_key
        )
        SELECT
            (SELECT COALESCE(SUM(leavers), 0) FROM leavers_by_boundary) AS leavers,
            (SELECT AVG(headcount) FROM headcount_per_snapshot) AS average_headcount
    """
    row = _rows(con, sql)[0]
    leavers, avg_headcount = row["leavers"], row["average_headcount"]
    period_days = (_parse(request.period_end) - _parse(request.period_start)).days + 1
    annualisation = 365 / period_days
    rate = (leavers / avg_headcount) * annualisation if avg_headcount else None
    return [{"turnover_rate_pct": rate}]


def ebitda(con: duckdb.DuckDBPyConnection, request: QueryRequest, registry: dict) -> list[dict]:
    """Gross Profit - Operating Expenses. Excludes depreciation/amortisation."""
    start_key = _date_key(_parse(request.period_start))
    end_key = _date_key(_parse(request.period_end))
    sql = f"""
        WITH gross_profit AS (
            SELECT SUM(net_sales_amount_eur) - SUM(cost_amount_eur) AS value
            FROM core.fact_sales_line WHERE date_key BETWEEN {start_key} AND {end_key}
        ),
        opex AS (
            SELECT SUM(debit_amount_eur) - SUM(credit_amount_eur) AS value
            FROM core.fact_gl_entry
            WHERE account_type = 'OPEX' AND date_key BETWEEN {start_key} AND {end_key}
        )
        SELECT (SELECT value FROM gross_profit) - (SELECT value FROM opex) AS ebitda
    """
    return _rows(con, sql)


def ebitda_margin_pct(
    con: duckdb.DuckDBPyConnection, request: QueryRequest, registry: dict
) -> list[dict]:
    """EBITDA / NULLIF(Revenue, 0).

    `ebitda_value` is `None` for any period that captures no OPEX posting --
    `fact_gl_entry` posts OPEX exactly once per calendar month, on the last
    day (verified against the built `dev` warehouse: 12 distinct OPEX
    posting dates in 2025, one per month), so any period not spanning a
    month-end returns `NULL` from `ebitda()`'s own SQL. Guarded explicitly
    here rather than left to raise `TypeError` on `None / revenue` -- found
    while building EATP-023, which queries this metric at a weekly grain.
    """
    ebitda_value = ebitda(con, request, registry)[0]["ebitda"]
    start_key = _date_key(_parse(request.period_start))
    end_key = _date_key(_parse(request.period_end))
    revenue = _rows(
        con,
        f"SELECT SUM(net_sales_amount_eur) AS revenue FROM core.fact_sales_line WHERE date_key BETWEEN {start_key} AND {end_key}",
    )[0]["revenue"]
    if ebitda_value is None or not revenue:
        return [{"ebitda_margin_pct": None}]
    return [{"ebitda_margin_pct": ebitda_value / revenue}]


def days_payable_outstanding(
    con: duckdb.DuckDBPyConnection, request: QueryRequest, registry: dict
) -> list[dict]:
    """Accounts Payable / NULLIF(Cost of Goods Sold, 0) * 365. Accounts
    Payable = open (unpaid) invoice_amount_eur as of the period end.

    The catalog formula's `* 365` assumes `Cost of Goods Sold` is an annual
    figure -- true only when `request.period_start`/`period_end` happen to
    span exactly 365 days, the same assumption `inventory_turnover` above
    makes explicit by scaling its own COGS term to 365 days before dividing
    ("Annualise by scaling to 365 days", kpi-catalog.md). This function
    skipped that scaling, so every caller querying a period other than a
    full year got a silently wrong multiple: a period's raw (non-annualised)
    COGS divided AP by a fraction of the true annual figure, then multiplied
    by 365 anyway. Every existing caller (EATP-011/014) only ever queries a
    full fiscal year, where the missing scaling factor is 1 and the bug is
    invisible -- found while building EATP-023, which queries this metric at
    a monthly grain: FY2025 correctly returns ~136 days, December 2025 alone
    returned ~1,198 days (an ~8.8x inflation) before this fix, using the
    same annualisation `inventory_turnover` already applies.
    """
    end_key = _date_key(_parse(request.period_end))
    start_key = _date_key(_parse(request.period_start))
    ap_sql = f"""
        SELECT SUM(invoice_amount_eur) AS ap
        FROM core.fact_ap_invoice
        WHERE payment_status = 'OPEN' AND invoice_date_key <= {end_key}
    """
    ap = _rows(con, ap_sql)[0]["ap"] or 0.0
    cogs_sql = f"""
        SELECT SUM(cost_amount_eur) AS cogs FROM core.fact_sales_line
        WHERE date_key BETWEEN {start_key} AND {end_key}
    """
    cogs = _rows(con, cogs_sql)[0]["cogs"]
    if not cogs:
        return [{"days_payable_outstanding": None}]
    period_days = (_parse(request.period_end) - _parse(request.period_start)).days + 1
    cogs_annualised = cogs * (365 / period_days)
    return [{"days_payable_outstanding": ap / cogs_annualised * 365}]
