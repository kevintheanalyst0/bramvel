from eatp003.catalog_parser import SECTION_DOMAINS, parse_catalog


def test_parses_every_domain_section():
    rows = parse_catalog()
    assert len(rows) == 70  # matches EATP-002's own count of kpi-catalog.md rows
    assert {row.domain for row in rows} == set(SECTION_DOMAINS.values())


def test_domain_row_counts_match_the_catalog():
    rows = parse_catalog()
    counts = {}
    for row in rows:
        counts[row.domain] = counts.get(row.domain, 0) + 1
    assert counts == {
        "sales": 17,
        "inventory": 10,
        "procurement": 9,
        "finance": 9,
        "customer": 8,
        "hr": 8,
        "logistics": 5,
        "customer_service": 4,
    }


def test_stops_before_contested_definitions_section():
    rows = parse_catalog()
    names = {row.display_name for row in rows}
    # "Sales", "Margin", "Revenue" etc. are terms in that section's Term
    # column, never metric names in a domain table.
    assert "Sales" not in names
    assert "Margin" not in names


def test_extracts_formula_inside_backticks_and_trailing_annotation():
    rows = parse_catalog()
    net_sales = next(r for r in rows if r.domain == "sales" and r.display_name == "Net Sales")
    assert net_sales.formula == "SUM(net_sales_amount_eur)"
    assert net_sales.formula_annotation == ""

    on_hand = next(r for r in rows if r.domain == "inventory" and r.display_name == "On-Hand Units")
    assert on_hand.formula == "SUM(on_hand_quantity)"
    assert "latest snapshot" in on_hand.formula_annotation


def test_row_with_no_backticked_formula_is_a_pure_placeholder():
    rows = parse_catalog()
    finance_margin = next(
        r for r in rows if r.domain == "finance" and r.display_name == "Gross Margin %"
    )
    assert finance_margin.formula == ""
    assert "same as sales" in finance_margin.formula_annotation.lower()


def test_every_row_has_non_empty_grain_and_display_name():
    for row in parse_catalog():
        assert row.display_name.strip()
        assert row.grain.strip()
