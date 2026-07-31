from eatp007_graph.build import _column_node_id, _slug, build_graph
from eatp007_parser.manifest import Manifest, Relation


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


def test_column_node_id_is_stable_and_readable():
    relation = _relation(name="fact_sales_line", layer="core")
    assert (
        _column_node_id(relation, "net_sales_amount_eur")
        == "core:fact_sales_line.net_sales_amount_eur"
    )


def test_slug_normalises_measure_display_names():
    assert _slug("Gross Margin %") == "gross_margin"
    assert _slug("Cases per 1,000 Transactions") == "cases_per_1_000_transactions"


def test_build_graph_connects_a_core_column_to_its_semantic_metric(tmp_path):
    """Integration check against the real semantic registry (EATP-002):
    fact_sales_line.net_sales_amount_eur backs the "Net Sales" metric in
    bramvel_platform/semantic/registry/sales.yaml.
    """
    upstream = _relation(
        name="stg_pos__sales_line",
        schema="stg",
        identifier="stg_pos__sales_line",
        layer="stg",
        model_kind="staging",
        columns=("net_sales_amount_eur",),
        compiled_code="select net_sales_amount_eur from x",
    )
    fact_sales_line = _relation(
        name="fact_sales_line",
        columns=("net_sales_amount_eur",),
        compiled_code='select net_sales_amount_eur from "bramvel"."stg"."stg_pos__sales_line"',
        depends_on=(upstream.unique_id,),
    )
    manifest = Manifest(
        relations={r.unique_id: r for r in (upstream, fact_sales_line)},
        relation_index={
            (r.database.lower(), r.schema.lower(), r.identifier.lower()): r.unique_id
            for r in (upstream, fact_sales_line)
        },
        generated_at=None,
    )

    graph = build_graph(manifest, tmp_path / "no_measures.dax")

    column_id = "core:fact_sales_line.net_sales_amount_eur"
    assert column_id in graph.nodes
    downstream_metric_ids = graph.downstream_of(column_id)
    assert "semantic:net_sales" in downstream_metric_ids


def test_build_graph_tolerates_a_missing_measures_file(tmp_path):
    manifest = Manifest(relations={}, relation_index={}, generated_at=None)
    graph = build_graph(manifest, tmp_path / "does_not_exist.dax")
    assert all(n.layer != "powerbi" for n in graph.nodes.values())
