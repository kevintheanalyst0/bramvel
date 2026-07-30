import json

from eatp004_harvest.manifest import parse_manifest

FIXTURE = {
    "metadata": {"generated_at": "2026-07-30T04:51:14.165674Z"},
    "nodes": {
        "model.bramvel_dwh.dim_product": {
            "resource_type": "model",
            "schema": "core",
            "name": "dim_product",
            "description": "One SKU version.",
            "config": {"materialized": "table"},
            "fqn": ["bramvel_dwh", "core", "dimensions", "dim_product"],
            "columns": {
                "product_key": {"description": "Surrogate key."},
                "category": {"description": ""},
            },
        },
        "model.bramvel_dwh.fact_sales_line": {
            "resource_type": "model",
            "schema": "core",
            "name": "fact_sales_line",
            "description": "One line per transaction.",
            "config": {"materialized": "incremental"},
            "fqn": ["bramvel_dwh", "core", "facts", "fact_sales_line"],
            "columns": {},
        },
        "test.bramvel_dwh.not_null_dim_product_product_key": {
            "resource_type": "test",
            "schema": "core",
        },
    },
}


def _write_fixture(tmp_path):
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(FIXTURE))
    return path


def test_only_models_are_parsed(tmp_path):
    models, _ = parse_manifest(_write_fixture(tmp_path))
    assert {m.name for m in models} == {"dim_product", "fact_sales_line"}


def test_kind_derived_from_fqn(tmp_path):
    models, _ = parse_manifest(_write_fixture(tmp_path))
    by_name = {m.name: m for m in models}
    assert by_name["dim_product"].kind == "dimension"
    assert by_name["fact_sales_line"].kind == "fact"


def test_materialization_and_description(tmp_path):
    models, _ = parse_manifest(_write_fixture(tmp_path))
    dim_product = next(m for m in models if m.name == "dim_product")
    assert dim_product.materialization == "table"
    assert dim_product.description == "One SKU version."


def test_column_descriptions_preserved_including_blank(tmp_path):
    models, _ = parse_manifest(_write_fixture(tmp_path))
    dim_product = next(m for m in models if m.name == "dim_product")
    assert dim_product.columns["product_key"].description == "Surrogate key."
    assert dim_product.columns["category"].description == ""


def test_manifest_generated_at_is_returned(tmp_path):
    _, generated_at = parse_manifest(_write_fixture(tmp_path))
    assert generated_at == "2026-07-30T04:51:14.165674Z"


def test_mart_model_kind_is_mart(tmp_path):
    fixture = json.loads(json.dumps(FIXTURE))
    fixture["nodes"]["model.bramvel_dwh.mart_sales_daily"] = {
        "resource_type": "model",
        "schema": "mart_sales",
        "name": "mart_sales_daily",
        "description": "",
        "config": {"materialized": "table"},
        "fqn": ["bramvel_dwh", "mart_sales", "mart_sales_daily"],
        "columns": {},
    }
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(fixture))
    models, _ = parse_manifest(path)
    mart = next(m for m in models if m.name == "mart_sales_daily")
    assert mart.kind == "mart"
