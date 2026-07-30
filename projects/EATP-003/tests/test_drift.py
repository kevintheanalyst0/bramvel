from dataclasses import replace

from eatp003.catalog_parser import CatalogRow, parse_catalog
from eatp003.drift import check_drift

from bramvel_platform.semantic.engine.registry import Metric, Term, load_registry


def test_no_coverage_gaps_on_the_real_corpus():
    rows = parse_catalog()
    registry = load_registry()
    findings = check_drift(rows, registry)
    coverage_kinds = {"missing_in_registry", "orphan_in_registry"}
    assert not [f for f in findings if f.kind in coverage_kinds]


def test_known_documented_mismatches_are_reported():
    """Locks in that the checker actually has teeth on the real corpus: these
    are pre-existing, documented differences between the catalog's prose
    formula and the registry's real column names (see registry/*.yaml notes).
    """
    rows = parse_catalog()
    registry = load_registry()
    findings = check_drift(rows, registry)
    mismatched_names = {f.metric_name for f in findings if f.kind == "formula_mismatch"}
    assert "purchase_orders" in mismatched_names  # catalog: purchase_order_id, registry: po_number
    assert "shipments" in mismatched_names  # catalog: shipment_id, registry: leg_number


def test_detects_a_missing_registry_entry():
    rows = parse_catalog()
    registry = dict(load_registry())
    del registry["net_sales"]

    findings = check_drift(rows, registry)
    missing = [f for f in findings if f.kind == "missing_in_registry"]
    assert any(f.display_name == "Net Sales" and f.domain == "sales" for f in missing)


def test_detects_an_orphan_registry_entry():
    rows = parse_catalog()
    registry = dict(load_registry())
    registry["not_a_real_metric"] = Metric(
        name="not_a_real_metric",
        display_name="Not A Real Metric",
        domain="sales",
        grain="any",
        status="available",
        type="base",
        terms=(Term(fact="fact_sales_line", expression="SUM(net_sales_amount_eur)"),),
    )

    findings = check_drift(rows, registry)
    orphans = [f for f in findings if f.kind == "orphan_in_registry"]
    assert any(f.metric_name == "not_a_real_metric" for f in orphans)


def test_detects_a_formula_mismatch_when_a_registry_column_disagrees():
    """The acceptance criterion in one line: make the two sources disagree,
    confirm the checker fails (reports it), on a metric that matches cleanly
    on the real, unmodified corpus.
    """
    rows = parse_catalog()
    registry = dict(load_registry())

    baseline = check_drift(rows, registry)
    assert not [f for f in baseline if f.metric_name == "gross_sales"]

    tampered = replace(
        registry["gross_sales"],
        terms=(Term(fact="fact_sales_line", expression="SUM(some_unrelated_column_eur)"),),
    )
    registry["gross_sales"] = tampered

    findings = check_drift(rows, registry)
    mismatches = [f for f in findings if f.metric_name == "gross_sales"]
    assert mismatches, "expected a formula_mismatch once the registry column no longer matches"
    assert mismatches[0].kind == "formula_mismatch"


def test_computed_metric_mismatch_is_also_detected():
    rows = parse_catalog()
    registry = dict(load_registry())

    tampered = replace(registry["ebitda"], notes="Totally unrelated text with no formula in it.")
    registry["ebitda"] = tampered

    findings = check_drift(rows, registry)
    assert any(f.metric_name == "ebitda" and f.kind == "formula_mismatch" for f in findings)


def test_blocked_metrics_are_never_formula_checked():
    rows = parse_catalog()
    registry = load_registry()
    blocked_names = {m.name for m in registry.values() if m.status == "blocked"}
    findings = check_drift(rows, registry)
    assert not [f for f in findings if f.metric_name in blocked_names]


def test_placeholder_alias_row_needs_no_formula_of_its_own():
    """kpi-catalog.md's Finance "Gross Margin %" row is literally "Same as
    Sales" with no backticked formula — that's not a coverage gap or a
    formula mismatch, it's the catalog documenting an alias in prose.
    """
    rows = parse_catalog()
    registry = load_registry()
    findings = check_drift(rows, registry)
    assert not [f for f in findings if f.domain == "finance" and f.display_name == "Gross Margin %"]


def test_catalog_row_type_is_importable_for_fixtures():
    # sanity: CatalogRow is constructible directly (used implicitly above via parse_catalog)
    row = CatalogRow(
        domain="sales",
        display_name="X",
        formula="SUM(x)",
        formula_annotation="",
        grain="any",
        notes="",
    )
    assert row.display_name == "X"
