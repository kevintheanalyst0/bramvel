import json

import pytest
from eatp004_store.store import MetadataStore

SNAPSHOT = {
    "harvested_at": "2026-07-30T05:00:00Z",
    "dbt_manifest_generated_at": "2026-07-30T04:51:14Z",
    "tables": [
        {
            "schema": "core",
            "name": "dim_product",
            "kind": "dimension",
            "description": "One SKU version.",
            "materialization": "table",
            "owner_project": "EATP-001",
            "row_count": 90570,
            "last_loaded_at": "2026-07-29T22:00:00",
            "columns": [
                {
                    "name": "product_key",
                    "data_type": "BIGINT",
                    "is_nullable": True,
                    "description": "Surrogate key.",
                },
                {
                    "name": "brand_name",
                    "data_type": "VARCHAR",
                    "is_nullable": True,
                    "description": "",
                },
            ],
        },
        {
            "schema": "core",
            "name": "fact_sales_line",
            "kind": "fact",
            "description": "One line per transaction.",
            "materialization": "incremental",
            "owner_project": "EATP-001",
            "row_count": 4795205,
            "last_loaded_at": "2026-07-29T22:51:00",
            "columns": [
                {
                    "name": "product_key",
                    "data_type": "BIGINT",
                    "is_nullable": True,
                    "description": "Foreign key to dim_product.",
                },
            ],
        },
    ],
}


@pytest.fixture()
def store(tmp_path):
    path = tmp_path / "snapshot.json"
    path.write_text(json.dumps(SNAPSHOT))
    return MetadataStore.from_file(path)


def test_get_returns_table(store):
    t = store.get("core", "dim_product")
    assert t is not None
    assert t.description == "One SKU version."


def test_get_unknown_returns_none(store):
    assert store.get("core", "does_not_exist") is None


def test_search_by_table_name(store):
    # fact_sales_line's own product_key column is documented as "Foreign key
    # to dim_product.", so it legitimately matches too -- search is meant to
    # surface a table by any of its columns' descriptions, not just its name.
    results = store.search(query="dim_product")
    assert {t.name for t in results} == {"dim_product", "fact_sales_line"}


def test_search_by_column_name_matches_parent_table(store):
    results = store.search(query="brand_name")
    assert [t.name for t in results] == ["dim_product"]


def test_search_filters_by_kind(store):
    results = store.search(kind="fact")
    assert [t.name for t in results] == ["fact_sales_line"]


def test_schemas_and_owners(store):
    assert store.schemas() == ["core"]
    assert store.owners() == ["EATP-001"]


def test_coverage_counts_documented_columns(store):
    coverage = store.coverage()
    assert coverage["total_columns"] == 3
    assert coverage["documented_columns"] == 2
    assert coverage["total_tables"] == 2
    assert coverage["documented_tables"] == 2
