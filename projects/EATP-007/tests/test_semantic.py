from eatp007_parser.semantic import _columns_in_expression, all_metric_edges, metric_edges

from bramvel_platform.semantic.engine.registry import Metric, Term


def test_columns_in_expression_sum():
    assert _columns_in_expression("SUM(gross_sales_amount_eur)") == {"gross_sales_amount_eur"}


def test_columns_in_expression_count_distinct():
    assert _columns_in_expression("COUNT(DISTINCT sales_transaction_key)") == {
        "sales_transaction_key"
    }


def test_columns_in_expression_count_star_has_no_column():
    assert _columns_in_expression("COUNT(*)") == set()


def test_columns_in_expression_with_filter():
    expr = "SUM(net_sales_amount_eur) FILTER (WHERE promotion_key <> -2)"
    assert _columns_in_expression(expr) == {"net_sales_amount_eur", "promotion_key"}


def _base_metric(**kwargs) -> Metric:
    defaults = dict(
        name="net_sales",
        display_name="Net Sales",
        domain="sales",
        grain="any",
        status="available",
        type="base",
    )
    defaults.update(kwargs)
    return Metric(**defaults)


def test_base_metric_produces_one_edge_per_term_column():
    metric = _base_metric(
        terms=(Term(fact="fact_sales_line", expression="SUM(net_sales_amount_eur)"),)
    )
    edges = metric_edges(metric)
    assert len(edges) == 1
    assert edges[0].fact == "fact_sales_line"
    assert edges[0].column == "net_sales_amount_eur"


def test_ratio_metric_covers_numerator_and_denominator():
    metric = _base_metric(
        name="gross_margin_pct",
        type="ratio",
        numerator=(Term(fact="fact_sales_line", expression="SUM(net_sales_amount_eur)"),),
        denominator=(Term(fact="fact_sales_line", expression="SUM(cost_amount_eur)"),),
    )
    edges = metric_edges(metric)
    columns = {e.column for e in edges}
    assert columns == {"net_sales_amount_eur", "cost_amount_eur"}


def test_alias_metric_points_at_its_target():
    metric = _base_metric(name="revenue", type="alias", alias_of="net_sales")
    edges = metric_edges(metric)
    assert len(edges) == 1
    assert edges[0].note == "alias_of:net_sales"
    assert edges[0].fact is None


def test_computed_metric_resolves_via_the_real_registry():
    """Integration check against the actual semantic layer (EATP-002) --
    `active_customers` is declared `type: computed` in
    bramvel_platform/semantic/registry/customer.yaml and its Python
    implementation in engine/computed.py reads fact_sales_transaction.
    """
    metric = _base_metric(name="active_customers", type="computed", computed="active_customers")
    edges = metric_edges(metric)
    assert any(e.fact == "fact_sales_transaction" for e in edges)


def test_all_metric_edges_runs_against_the_real_registry():
    edges = all_metric_edges()
    assert len(edges) > 0
    assert any(e.metric == "net_sales" for e in edges)
