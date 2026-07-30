from eatp003.lineage import ALIAS, BLOCKED, COMPUTED, SQL, resolve_all

from bramvel_platform.semantic.engine.registry import load_registry


def test_resolves_every_metric_in_the_registry():
    registry = load_registry()
    lineages = resolve_all(registry)
    assert set(lineages) == set(registry)


def test_every_available_metric_has_at_least_one_physical_column():
    registry = load_registry()
    lineages = resolve_all(registry)
    for name, metric in registry.items():
        if not metric.is_available:
            continue
        lineage = lineages[name]
        assert lineage.kind != BLOCKED
        assert len(lineage.columns) >= 1, f"{name} ({lineage.kind}) resolved to zero columns"


def test_every_blocked_metric_reports_blocked_not_a_fake_empty_success():
    registry = load_registry()
    lineages = resolve_all(registry)
    for name, metric in registry.items():
        if metric.is_available:
            continue
        lineage = lineages[name]
        assert lineage.kind == BLOCKED
        assert lineage.columns == ()
        assert lineage.blocked_reason == metric.blocked_reason


def test_alias_inherits_its_target_lineage():
    registry = load_registry()
    lineages = resolve_all(registry)
    revenue = lineages["revenue"]
    net_sales = lineages["net_sales"]
    assert revenue.kind == ALIAS
    assert revenue.columns == net_sales.columns


def test_base_and_ratio_columns_come_from_the_metrics_own_fact_tables():
    registry = load_registry()
    lineages = resolve_all(registry)
    gross_margin = lineages["gross_margin_pct"]
    assert gross_margin.kind == SQL
    tables = {c.table for c in gross_margin.columns}
    assert tables == {"fact_sales_line"}
    columns = {c.column for c in gross_margin.columns}
    assert columns == {"net_sales_amount_eur", "cost_amount_eur"}


def test_computed_metric_reports_its_python_function():
    registry = load_registry()
    lineages = resolve_all(registry)
    ebitda = lineages["ebitda"]
    assert ebitda.kind == COMPUTED
    assert ebitda.computed_function == "bramvel_platform.semantic.engine.computed.ebitda"
    tables = {c.table for c in ebitda.columns}
    assert tables == {"fact_sales_line", "fact_gl_entry"}
    # each real column must land on the table it actually belongs to, not
    # every table the function happens to touch (the cartesian-product bug
    # this attribution scheme was written to avoid)
    by_table = {}
    for c in ebitda.columns:
        by_table.setdefault(c.table, set()).add(c.column)
    assert "net_sales_amount_eur" in by_table["fact_sales_line"]
    assert "net_sales_amount_eur" not in by_table.get("fact_gl_entry", set())
    assert "debit_amount_eur" in by_table["fact_gl_entry"]
    assert "debit_amount_eur" not in by_table.get("fact_sales_line", set())


def test_computed_metric_that_delegates_to_a_helper_still_resolves():
    """active_customers holds no SQL itself — it delegates entirely to the
    private helper `_active_customers_key_set`.
    """
    registry = load_registry()
    lineages = resolve_all(registry)
    active_customers = lineages["active_customers"]
    assert active_customers.kind == COMPUTED
    assert len(active_customers.columns) >= 1
    assert any(c.table == "fact_sales_transaction" for c in active_customers.columns)
