from eatp005_matching.supplier_matching import build_supplier_crosswalk, find_supplier_pairs
from eatp005_survivorship.supplier_survivorship import resolve_supplier_address


def _supplier(supplier_id, name, country, address, otif_rate):
    return {
        "supplier_id": supplier_id,
        "supplier_name": name,
        "country": country,
        "address": address,
        "otif_rate": otif_rate,
    }


def test_finds_near_duplicate_suppliers_by_name_and_address():
    suppliers = [
        _supplier("S1", "Acme Logistics S.A.", "Spain", "Calle Industria 12, Madrid", 0.95),
        _supplier("S2", "Acme Logistics SA", "Spain", "C. Industria 12, Madrid", 0.90),
    ]
    pairs = find_supplier_pairs(suppliers)
    assert len(pairs) == 1
    assert pairs[0].method == "probabilistic"


def test_does_not_match_unrelated_suppliers_in_same_country():
    suppliers = [
        _supplier("S1", "Acme Logistics S.A.", "Spain", "Calle Industria 12, Madrid", 0.95),
        _supplier("S2", "Iberia Foods Group", "Spain", "Avenida del Mar 88, Valencia", 0.90),
    ]
    assert find_supplier_pairs(suppliers) == []


def test_does_not_match_across_countries():
    suppliers = [
        _supplier("S1", "Acme Logistics S.A.", "Spain", "Calle Industria 12, Madrid", 0.95),
        _supplier("S2", "Acme Logistics SA", "Portugal", "R. Industria 12, Lisboa", 0.90),
    ]
    assert find_supplier_pairs(suppliers) == []


def test_crosswalk_elects_higher_otif_as_golden():
    suppliers = [
        _supplier("S1", "Acme Logistics S.A.", "Spain", "Calle Industria 12, Madrid", 0.80),
        _supplier("S2", "Acme Logistics SA", "Spain", "C. Industria 12, Madrid", 0.97),
    ]
    pairs = find_supplier_pairs(suppliers)
    rows = build_supplier_crosswalk(suppliers, pairs)
    by_id = {row["source_supplier_id"]: row for row in rows}
    assert by_id["S2"]["is_canonical"] is True
    assert by_id["S1"]["golden_supplier_id"] == "S2"


def test_resolve_supplier_address_prefers_most_complete():
    candidates = [
        {"supplier_id": "S1", "address": "C. Industria 12"},
        {"supplier_id": "S2", "address": "Calle Industria 12, Planta 3, Madrid, Spain"},
    ]
    resolved = resolve_supplier_address(candidates)
    assert resolved.winning_source_id == "S2"
    assert resolved.golden_address == "Calle Industria 12, Planta 3, Madrid, Spain"
