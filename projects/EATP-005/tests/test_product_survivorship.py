from eatp005_matching.product_attribute_matching import find_category_conflicts
from eatp005_survivorship.product_survivorship import resolve_category


def test_erp_always_wins():
    resolved = resolve_category("Beverages", "Grocery")
    assert resolved.resolved_category == "Beverages"
    assert resolved.winning_source == "erp"
    assert resolved.has_conflict is True


def test_no_conflict_when_categories_agree():
    resolved = resolve_category("Dairy", "Dairy")
    assert resolved.has_conflict is False
    assert resolved.resolved_category == "Dairy"


def test_find_category_conflicts_only_returns_disagreeing_products():
    products = [
        {"product_id": "SKU1", "category": "Dairy", "pos_category": "Dairy"},
        {"product_id": "SKU2", "category": "Bakery", "pos_category": "Frozen"},
    ]
    conflicts = find_category_conflicts(products)
    assert len(conflicts) == 1
    assert conflicts[0]["product_id"] == "SKU2"
    assert conflicts[0]["erp_category"] == "Bakery"
    assert conflicts[0]["pos_category"] == "Frozen"
