import json

import duckdb
from eatp004_harvest.run import run_harvest


def _build_fixtures(tmp_path):
    manifest = {
        "metadata": {"generated_at": "2026-07-30T04:51:14Z"},
        "nodes": {
            "model.bramvel_dwh.dim_thing": {
                "resource_type": "model",
                "schema": "core",
                "name": "dim_thing",
                "description": "A thing.",
                "config": {"materialized": "table"},
                "fqn": ["bramvel_dwh", "core", "dimensions", "dim_thing"],
                "columns": {"thing_id": {"description": "The natural id."}},
            },
            "model.bramvel_dwh.dim_stg_only": {
                "resource_type": "model",
                "schema": "stg",
                "name": "stg_thing",
                "description": "Out of scope.",
                "config": {"materialized": "view"},
                "fqn": ["bramvel_dwh", "staging", "stg_thing"],
                "columns": {},
            },
        },
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest))

    duckdb_path = tmp_path / "wh.duckdb"
    con = duckdb.connect(str(duckdb_path))
    con.execute("CREATE SCHEMA core")
    con.execute("CREATE SCHEMA stg")
    con.execute(
        "CREATE TABLE core.dim_thing (thing_key BIGINT, thing_id VARCHAR, loaded_at TIMESTAMP)"
    )
    con.execute("INSERT INTO core.dim_thing VALUES (1, 'a', TIMESTAMP '2026-07-01 00:00:00')")
    con.execute("CREATE TABLE stg.stg_thing (x INTEGER)")
    con.close()

    return manifest_path, duckdb_path


def test_only_in_scope_schemas_are_harvested(tmp_path):
    manifest_path, duckdb_path = _build_fixtures(tmp_path)
    snapshot = run_harvest(manifest_path, duckdb_path)
    assert [t["schema"] for t in snapshot["tables"]] == ["core"]


def test_manifest_description_and_physical_stats_are_merged(tmp_path):
    manifest_path, duckdb_path = _build_fixtures(tmp_path)
    snapshot = run_harvest(manifest_path, duckdb_path)
    table = snapshot["tables"][0]
    assert table["name"] == "dim_thing"
    assert table["description"] == "A thing."
    assert table["row_count"] == 1
    assert table["last_loaded_at"] == "2026-07-01T00:00:00"
    assert table["owner_project"] == "EATP-001"


def test_column_description_falls_back_to_standard_columns(tmp_path):
    manifest_path, duckdb_path = _build_fixtures(tmp_path)
    snapshot = run_harvest(manifest_path, duckdb_path)
    columns = {c["name"]: c for c in snapshot["tables"][0]["columns"]}
    assert columns["thing_id"]["description"] == "The natural id."  # manifest wins
    assert columns["thing_key"]["description"] == "Surrogate key."  # fallback
    assert columns["loaded_at"]["description"]  # fallback, non-empty


def test_two_runs_differ_only_in_harvested_at(tmp_path):
    manifest_path, duckdb_path = _build_fixtures(tmp_path)
    first = run_harvest(manifest_path, duckdb_path)
    second = run_harvest(manifest_path, duckdb_path)
    first.pop("harvested_at")
    second.pop("harvested_at")
    assert first == second
