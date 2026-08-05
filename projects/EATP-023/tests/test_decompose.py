"""Integration tests for src/explain/decompose.py against the built `dev`
warehouse -- the charter's "Variance explanation decomposes into dimensions
that sum back to the total variance" acceptance criterion, verified
directly rather than assumed from the implementation.
"""

from __future__ import annotations

import pytest
from eatp023_src.explain.decompose import NotDecomposableError, decompose

CURRENT = ("2025-12-22", "2025-12-28")
PRIOR = ("2025-12-15", "2025-12-21")


def test_contributions_sum_to_the_total_delta(con, registry, warehouse_built):
    result = decompose(con, "net_sales", "store.country_code", CURRENT, PRIOR, registry)
    assert sum(c.delta for c in result.contributions) == pytest.approx(result.total_delta, abs=1e-6)


def test_total_delta_matches_the_ungrouped_company_wide_figure(con, registry, warehouse_built):
    from bramvel_platform.semantic.engine.builder import QueryRequest
    from bramvel_platform.semantic.engine.resolver import resolve

    result = decompose(con, "net_sales", "store.country_code", CURRENT, PRIOR, registry)

    current_total = resolve(
        con,
        QueryRequest(metric="net_sales", period_start=CURRENT[0], period_end=CURRENT[1]),
        registry,
    )[0]["net_sales"]
    prior_total = resolve(
        con, QueryRequest(metric="net_sales", period_start=PRIOR[0], period_end=PRIOR[1]), registry
    )[0]["net_sales"]

    assert result.total_delta == pytest.approx(current_total - prior_total, abs=1e-6)


def test_shares_of_total_delta_sum_to_one(con, registry, warehouse_built):
    result = decompose(con, "net_sales", "store.country_code", CURRENT, PRIOR, registry)
    total_share = sum(
        c.share_of_total_delta for c in result.contributions if c.share_of_total_delta is not None
    )
    assert total_share == pytest.approx(1.0, abs=1e-6)


def test_contributions_are_sorted_by_absolute_delta_descending(con, registry, warehouse_built):
    result = decompose(con, "net_sales", "store.country_code", CURRENT, PRIOR, registry)
    magnitudes = [abs(c.delta) for c in result.contributions]
    assert magnitudes == sorted(magnitudes, reverse=True)


def test_ratio_metric_is_refused_with_a_clear_error(con, registry, warehouse_built):
    with pytest.raises(NotDecomposableError):
        decompose(con, "gross_margin_pct", "store.country_code", CURRENT, PRIOR, registry)


def test_every_role_decomposition_target_sums_correctly(con, registry, warehouse_built):
    """Every role's actual decomposition_metric/dimension pair
    (`roles.py`), not just the CEO's, must sum back to the total delta.
    """
    from datetime import date

    from eatp023_src.briefing.generator import _current_period, _prior_period
    from eatp023_src.briefing.roles import ROLES, decomposition_cadence

    as_of = date(2025, 12, 31)
    for role in ROLES.values():
        cadence = decomposition_cadence(role)
        current_start, current_end = _current_period(cadence, as_of)
        prior_start, prior_end = _prior_period(cadence, current_start, current_end)
        result = decompose(
            con,
            role.decomposition_metric,
            role.decomposition_dimension,
            (str(current_start), str(current_end)),
            (str(prior_start), str(prior_end)),
            registry,
        )
        actual_sum = sum(c.delta for c in result.contributions)
        assert actual_sum == pytest.approx(result.total_delta, abs=1e-6), role.code
