import pytest
from eatp004_harvest.ownership import owner_for_schema


def test_core_is_owned_by_eatp_001():
    assert owner_for_schema("core") == "EATP-001"


def test_mapped_mart_domain_returns_its_bi_project():
    assert owner_for_schema("mart_sales") == "EATP-008"
    assert owner_for_schema("mart_inventory") == "EATP-009"
    assert owner_for_schema("mart_hr") == "EATP-013"


def test_unmapped_mart_domain_is_unassigned():
    assert owner_for_schema("mart_logistics") == "Unassigned"


def test_out_of_scope_schema_raises():
    with pytest.raises(ValueError, match="out of this catalog's scope"):
        owner_for_schema("stg")
    with pytest.raises(ValueError, match="out of this catalog's scope"):
        owner_for_schema("raw")
