import json

from eatp007_parser.manifest import load_manifest

FIXTURE = {
    "metadata": {"generated_at": "2026-07-30T04:51:14.165674Z"},
    "nodes": {
        "source.bramvel_dwh.raw.sales_line": {
            "resource_type": "source",
            "source_name": "raw",
            "database": "bramvel",
            "schema": "raw",
            "identifier": "sales_line",
            "name": "sales_line",
            "fqn": ["bramvel_dwh", "staging", "raw", "sales_line"],
            "columns": {},
            "depends_on": {"nodes": []},
        },
        "source.bramvel_dwh.mdm.customer_crosswalk": {
            "resource_type": "source",
            "source_name": "mdm",
            "database": "bramvel",
            "schema": "mdm",
            "identifier": "customer_crosswalk",
            "name": "customer_crosswalk",
            "fqn": ["bramvel_dwh", "staging", "mdm", "customer_crosswalk"],
            "columns": {},
            "depends_on": {"nodes": []},
        },
        "model.bramvel_dwh.stg_pos__sales_line": {
            "resource_type": "model",
            "database": "bramvel",
            "schema": "stg",
            "alias": "stg_pos__sales_line",
            "name": "stg_pos__sales_line",
            "fqn": ["bramvel_dwh", "staging", "pos", "stg_pos__sales_line"],
            "columns": {"line_id": {}, "transaction_id": {}},
            "compiled_code": "select line_id, transaction_id from 'raw/sales_line/*.parquet'",
            "depends_on": {"nodes": ["source.bramvel_dwh.raw.sales_line"]},
        },
        "model.bramvel_dwh.fact_sales_line": {
            "resource_type": "model",
            "database": "bramvel",
            "schema": "core",
            "alias": "fact_sales_line",
            "name": "fact_sales_line",
            "fqn": ["bramvel_dwh", "core", "facts", "fact_sales_line"],
            "columns": {"sales_line_key": {}, "line_id": {}},
            "compiled_code": 'select line_id from "bramvel"."stg"."stg_pos__sales_line"',
            "depends_on": {"nodes": ["model.bramvel_dwh.stg_pos__sales_line"]},
        },
        "model.bramvel_dwh.dim_sales_channel": {
            "resource_type": "model",
            "database": "bramvel",
            "schema": "core",
            "alias": "dim_sales_channel",
            "name": "dim_sales_channel",
            "fqn": ["bramvel_dwh", "core", "dimensions", "dim_sales_channel"],
            "columns": {"sales_channel_key": {}},
            "compiled_code": 'select key as sales_channel_key from "bramvel"."main"."sales_channel"',
            "depends_on": {"nodes": ["seed.bramvel_dwh.sales_channel"]},
        },
        "seed.bramvel_dwh.sales_channel": {
            "resource_type": "seed",
            "database": "bramvel",
            "schema": "main",
            "alias": "sales_channel",
            "name": "sales_channel",
            "fqn": ["bramvel_dwh", "sales_channel"],
            "columns": {"key": {}},
            "depends_on": {"nodes": []},
        },
    },
    "sources": {
        "source.bramvel_dwh.raw.sales_line": {
            "resource_type": "source",
            "source_name": "raw",
            "database": "bramvel",
            "schema": "raw",
            "identifier": "sales_line",
            "name": "sales_line",
            "fqn": ["bramvel_dwh", "staging", "raw", "sales_line"],
            "columns": {},
        },
        "source.bramvel_dwh.mdm.customer_crosswalk": {
            "resource_type": "source",
            "source_name": "mdm",
            "database": "bramvel",
            "schema": "mdm",
            "identifier": "customer_crosswalk",
            "name": "customer_crosswalk",
            "fqn": ["bramvel_dwh", "staging", "mdm", "customer_crosswalk"],
            "columns": {},
        },
    },
}


def _write(tmp_path):
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(FIXTURE))
    return path


def test_generated_at_is_returned(tmp_path):
    manifest = load_manifest(_write(tmp_path))
    assert manifest.generated_at == "2026-07-30T04:51:14.165674Z"


def test_layers_classified(tmp_path):
    manifest = load_manifest(_write(tmp_path))
    by_name = {r.name: r for r in manifest.relations.values()}
    assert by_name["sales_line"].layer == "raw"
    assert by_name["stg_pos__sales_line"].layer == "stg"
    assert by_name["fact_sales_line"].layer == "core"
    assert by_name["fact_sales_line"].model_kind == "fact"
    assert by_name["dim_sales_channel"].model_kind == "dimension"
    assert by_name["sales_channel"].layer == "seed"


def test_mdm_source_is_its_own_layer_not_raw(tmp_path):
    manifest = load_manifest(_write(tmp_path))
    crosswalk = next(r for r in manifest.relations.values() if r.name == "customer_crosswalk")
    assert crosswalk.layer == "mdm"
    assert crosswalk.source_system == "mdm"


def test_raw_source_system_comes_from_the_staging_model_that_reads_it(tmp_path):
    manifest = load_manifest(_write(tmp_path))
    raw = next(r for r in manifest.relations.values() if r.name == "sales_line")
    assert raw.source_system == "pos"


def test_by_location_resolves_case_insensitively(tmp_path):
    manifest = load_manifest(_write(tmp_path))
    relation = manifest.by_location("BRAMVEL", "Core", "Fact_Sales_Line")
    assert relation is not None
    assert relation.name == "fact_sales_line"


def test_by_location_returns_none_for_unknown_relation(tmp_path):
    manifest = load_manifest(_write(tmp_path))
    assert manifest.by_location("bramvel", "core", "does_not_exist") is None
