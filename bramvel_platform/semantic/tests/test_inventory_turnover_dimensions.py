"""Regression test: requesting Inventory Turnover (or Days of Inventory,
which delegates to it) grouped by a dimension `fact_inventory_snapshot`
doesn't carry (e.g. geography, only joinable on `fact_sales_line`) used to
raise an unhandled `KeyError` deep inside `computed.inventory_turnover` --
the COGS side's GROUP BY columns and the inventory side's silently
diverged. Discovered by EATP-022 asking "inventory turnover by country".
Now a clean `UnknownDimensionError`, same refusal shape as every other
ungoverned dimension request.
"""

import pytest

from bramvel_platform.semantic.engine.builder import QueryRequest, UnknownDimensionError
from bramvel_platform.semantic.engine.resolver import resolve


@pytest.mark.parametrize("metric_name", ["inventory_turnover", "days_of_inventory"])
def test_dimension_missing_from_inventory_snapshot_is_refused_cleanly(con, registry, metric_name):
    request = QueryRequest(
        metric=metric_name,
        dimensions=["geography.country_code"],
        period_start="2025-01-01",
        period_end="2025-12-31",
    )
    with pytest.raises(UnknownDimensionError):
        resolve(con, request, registry)


def test_dimension_available_on_both_facts_still_works(con, registry):
    request = QueryRequest(
        metric="inventory_turnover",
        dimensions=["store.store_format"],
        period_start="2025-01-01",
        period_end="2025-12-31",
    )
    rows = resolve(con, request, registry)
    assert len(rows) > 0
    assert all("store_store_format" in row and "inventory_turnover" in row for row in rows)
