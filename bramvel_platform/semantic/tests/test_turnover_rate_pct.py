"""Regression guard for the leaver-undercount bug EATP-013 found in
turnover_rate_pct (bramvel_platform/semantic/engine/computed.py): the old
query compared the last snapshot before the period against the *union* of
every snapshot inside it, so an employee who left mid-period but had been
present for part of it was never counted as a leaver at all -- correct only
for a single-month period. Verified independently here against a
hand-written month-by-month exit count, not a copy of the fixed query.
"""

import pytest

from bramvel_platform.semantic.engine.builder import QueryRequest
from bramvel_platform.semantic.engine.resolver import resolve

FY2025 = {"period_start": "2025-01-01", "period_end": "2025-12-31"}


def test_turnover_rate_pct_matches_month_by_month_hand_sql_over_a_full_year(con, registry):
    engine_value = resolve(con, QueryRequest(metric="turnover_rate_pct", **FY2025), registry)[0][
        "turnover_rate_pct"
    ]

    hand_leavers = con.execute("""
        WITH months AS (
            SELECT DISTINCT date_key FROM core.fact_employee_snapshot
            WHERE date_key BETWEEN 20241201 AND 20251231
        ),
        ordered AS (
            SELECT date_key, LEAD(date_key) OVER (ORDER BY date_key) AS next_date_key FROM months
        )
        SELECT COUNT(*)
        FROM ordered AS o
        INNER JOIN core.fact_employee_snapshot AS p ON p.date_key = o.date_key
        LEFT JOIN core.fact_employee_snapshot AS c
            ON c.employee_key = p.employee_key AND c.date_key = o.next_date_key
        WHERE o.next_date_key IS NOT NULL AND c.employee_key IS NULL
    """).fetchone()[0]
    hand_avg_headcount = con.execute("""
        SELECT AVG(headcount) FROM (
            SELECT date_key, COUNT(DISTINCT employee_key) AS headcount
            FROM core.fact_employee_snapshot
            WHERE date_key BETWEEN 20250101 AND 20251231
            GROUP BY date_key
        )
    """).fetchone()[0]
    # 2025 is not a leap year -- 365-day period, annualisation factor 1.0.
    hand_rate = hand_leavers / hand_avg_headcount

    assert engine_value == pytest.approx(hand_rate, rel=1e-9)


def test_turnover_rate_pct_full_year_leaver_count_is_not_the_old_understated_figure(con, registry):
    """The old method (before-period employees absent from the whole-period
    union) structurally undercounts at a full-year grain -- anyone who left
    mid-year but was present for part of it slipped through. Guards against
    silently reintroducing that method.
    """
    hand_leavers = con.execute("""
        WITH months AS (
            SELECT DISTINCT date_key FROM core.fact_employee_snapshot
            WHERE date_key BETWEEN 20241201 AND 20251231
        ),
        ordered AS (
            SELECT date_key, LEAD(date_key) OVER (ORDER BY date_key) AS next_date_key FROM months
        )
        SELECT COUNT(*)
        FROM ordered AS o
        INNER JOIN core.fact_employee_snapshot AS p ON p.date_key = o.date_key
        LEFT JOIN core.fact_employee_snapshot AS c
            ON c.employee_key = p.employee_key AND c.date_key = o.next_date_key
        WHERE o.next_date_key IS NOT NULL AND c.employee_key IS NULL
    """).fetchone()[0]

    stale_method_leavers = con.execute("""
        WITH before_period AS (
            SELECT DISTINCT employee_key FROM core.fact_employee_snapshot
            WHERE date_key = (SELECT MAX(date_key) FROM core.fact_employee_snapshot WHERE date_key < 20250101)
        ),
        during_period AS (
            SELECT DISTINCT employee_key FROM core.fact_employee_snapshot
            WHERE date_key BETWEEN 20250101 AND 20251231
        )
        SELECT COUNT(*) FROM before_period
        WHERE employee_key NOT IN (SELECT employee_key FROM during_period)
    """).fetchone()[0]

    assert hand_leavers > stale_method_leavers * 2


def test_turnover_rate_pct_single_month_period_is_unaffected_by_the_fix(con, registry):
    """A single-month period is the case the old method already handled
    correctly (the union and the last-month set are the same thing there) --
    this should still match a plain before/after snapshot diff.
    """
    engine_value = resolve(
        con,
        QueryRequest(
            metric="turnover_rate_pct", period_start="2025-06-01", period_end="2025-06-30"
        ),
        registry,
    )[0]["turnover_rate_pct"]

    hand_leavers = con.execute("""
        SELECT COUNT(*) FROM (
            SELECT employee_key FROM core.fact_employee_snapshot WHERE date_key = 20250501
        ) AS p
        LEFT JOIN (
            SELECT employee_key FROM core.fact_employee_snapshot WHERE date_key = 20250601
        ) AS c USING (employee_key)
        WHERE c.employee_key IS NULL
    """).fetchone()[0]
    hand_avg_headcount = con.execute("""
        SELECT AVG(headcount) FROM (
            SELECT date_key, COUNT(DISTINCT employee_key) AS headcount
            FROM core.fact_employee_snapshot
            WHERE date_key = 20250601
            GROUP BY date_key
        )
    """).fetchone()[0]
    annualisation = 365 / 30
    hand_rate = (hand_leavers / hand_avg_headcount) * annualisation

    assert engine_value == pytest.approx(hand_rate, rel=1e-9)
