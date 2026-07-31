from eatp007_parser.manifest import Manifest, Relation
from eatp007_parser.sql_lineage import all_direct_edges, direct_edges


def _relation(**kwargs) -> Relation:
    defaults = dict(
        kind="model",
        database="bramvel",
        schema="core",
        identifier="t",
        name="t",
        layer="core",
        model_kind="fact",
        source_system=None,
        columns=(),
        compiled_code=None,
        depends_on=(),
    )
    defaults.update(kwargs)
    return Relation(unique_id=f"model.bramvel_dwh.{defaults['name']}", **defaults)


def _manifest(*relations: Relation) -> Manifest:
    rel_map = {r.unique_id: r for r in relations}
    index = {
        (r.database.lower(), r.schema.lower(), r.identifier.lower()): r.unique_id for r in relations
    }
    return Manifest(relations=rel_map, relation_index=index, generated_at=None)


def test_direct_edges_resolve_real_upstream_column():
    upstream = _relation(
        name="stg_pos__sales_line",
        schema="stg",
        identifier="stg_pos__sales_line",
        layer="stg",
        model_kind="staging",
        columns=("gross_amount",),
        compiled_code="select gross_amount from x",
    )
    downstream = _relation(
        name="fact_sales_line",
        schema="core",
        identifier="fact_sales_line",
        columns=("gross_sales_amount",),
        compiled_code='select gross_amount as gross_sales_amount from "bramvel"."stg"."stg_pos__sales_line"',
        depends_on=(upstream.unique_id,),
    )
    manifest = _manifest(upstream, downstream)

    edges = direct_edges(manifest, downstream, "gross_sales_amount")
    assert len(edges) == 1
    assert edges[0].upstream.relation_id == upstream.unique_id
    assert edges[0].upstream.column == "gross_amount"
    assert edges[0].note is None


def test_constant_column_has_no_upstream_but_is_noted():
    relation = _relation(
        name="dim_x",
        model_kind="dimension",
        columns=("warehouse_key",),
        compiled_code="select -2 as warehouse_key",
    )
    manifest = _manifest(relation)

    edges = direct_edges(manifest, relation, "warehouse_key")
    assert len(edges) == 1
    assert edges[0].upstream is None
    assert edges[0].note == "-2 AS warehouse_key"


def test_source_or_seed_relation_has_no_edges():
    relation = _relation(name="sales_line", layer="raw", kind="source", compiled_code=None)
    manifest = _manifest(relation)
    assert direct_edges(manifest, relation, "anything") == []


def test_external_location_path_falls_back_to_the_sole_raw_dependency():
    """dbt-duckdb's `external_location` config compiles `source()` to a
    file-glob literal sqlglot can't resolve to a manifest relation by name
    -- see sql_lineage.py's `_sole_raw_dependency` docstring. A staging
    model reading exactly one raw source (etl.md's "one model per source
    table" rule) should still resolve.
    """
    raw = _relation(name="goods_receipt", layer="raw", kind="source", identifier="goods_receipt")
    stg = _relation(
        name="stg_wms__goods_receipt",
        schema="stg",
        identifier="stg_wms__goods_receipt",
        layer="stg",
        model_kind="staging",
        columns=("receipt_id",),
        compiled_code="select receipt_id from 'bramvel_platform/data/raw/goods_receipt/*.parquet'",
        depends_on=(raw.unique_id,),
    )
    manifest = _manifest(raw, stg)

    edges = direct_edges(manifest, stg, "receipt_id")
    assert len(edges) == 1
    assert edges[0].upstream.relation_id == raw.unique_id
    assert edges[0].upstream.column == "receipt_id"


def test_all_direct_edges_covers_every_documented_column():
    upstream = _relation(
        name="src",
        schema="stg",
        identifier="src",
        layer="stg",
        model_kind="staging",
        columns=("a", "b"),
        compiled_code="select a, b from x",
    )
    downstream = _relation(
        name="t",
        columns=("a", "b"),
        compiled_code='select a, b from "bramvel"."stg"."src"',
        depends_on=(upstream.unique_id,),
    )
    manifest = _manifest(upstream, downstream)

    edges = all_direct_edges(manifest)
    downstream_columns = {(e.downstream.relation_id, e.downstream.column) for e in edges}
    assert (downstream.unique_id, "a") in downstream_columns
    assert (downstream.unique_id, "b") in downstream_columns
    assert (upstream.unique_id, "a") in downstream_columns  # upstream's own columns are covered too
