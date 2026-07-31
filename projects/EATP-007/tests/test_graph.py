import pytest
from eatp007_graph.graph import LineageGraph, Node


def _node(id_, layer="core", **kwargs) -> Node:
    return Node(id=id_, layer=layer, label=id_, **kwargs)


def test_add_edge_requires_both_nodes_to_exist():
    graph = LineageGraph()
    graph.add_node(_node("a"))
    with pytest.raises(KeyError):
        graph.add_edge("a", "missing")


def test_traverse_upstream_and_downstream():
    graph = LineageGraph()
    for n in ("a", "b", "c"):
        graph.add_node(_node(n))
    graph.add_edge("a", "b")
    graph.add_edge("b", "c")

    assert graph.traverse("c", "upstream") == {"b": 1, "a": 2}
    assert graph.traverse("a", "downstream") == {"b": 1, "c": 2}


def test_traverse_respects_max_depth():
    graph = LineageGraph()
    for n in ("a", "b", "c"):
        graph.add_node(_node(n))
    graph.add_edge("a", "b")
    graph.add_edge("b", "c")

    assert graph.traverse("a", "downstream", max_depth=1) == {"b": 1}


def test_traverse_handles_diamonds_without_infinite_loop():
    graph = LineageGraph()
    for n in ("a", "b", "c", "d"):
        graph.add_node(_node(n))
    graph.add_edge("a", "b")
    graph.add_edge("a", "c")
    graph.add_edge("b", "d")
    graph.add_edge("c", "d")

    assert graph.traverse("a", "downstream") == {"b": 1, "c": 1, "d": 2}


def test_add_edge_is_idempotent():
    graph = LineageGraph()
    graph.add_node(_node("a"))
    graph.add_node(_node("b"))
    graph.add_edge("a", "b")
    graph.add_edge("a", "b")
    assert len(graph.edges) == 1


def test_re_adding_a_node_merges_constants_rather_than_overwriting():
    graph = LineageGraph()
    graph.add_node(_node("a", constants=("-1",)))
    graph.add_node(_node("a", constants=("-2",)))
    assert graph.nodes["a"].constants == ("-1", "-2")


def test_subgraph_only_includes_edges_between_selected_nodes():
    graph = LineageGraph()
    for n in ("a", "b", "c"):
        graph.add_node(_node(n))
    graph.add_edge("a", "b")
    graph.add_edge("b", "c")

    sub = graph.subgraph({"a", "b"})
    assert {n["id"] for n in sub["nodes"]} == {"a", "b"}
    assert sub["edges"] == [{"upstream": "a", "downstream": "b"}]


def test_to_dict_and_from_dict_round_trip():
    graph = LineageGraph()
    graph.add_node(_node("a", relation="fact_x", column="col", constants=("-2",)))
    graph.add_node(_node("b"))
    graph.add_edge("a", "b")

    restored = LineageGraph.from_dict(graph.to_dict())
    assert restored.nodes["a"].constants == ("-2",)
    assert restored.traverse("b", "upstream") == {"a": 1}
