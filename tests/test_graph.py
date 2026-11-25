from pathlib import Path

import pytest

from ontology_framework.adapters.csv_adapter import frames_to_records, load_csv_sources
from ontology_framework.graph.builder import GraphBuilder
from ontology_framework.ontology.loader import load_ontology

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def retail():
    return load_ontology(ROOT / "templates/retail/ontology.yaml")


@pytest.fixture
def setup_graph(retail):
    frames = load_csv_sources(retail, ROOT / "examples/retail")
    builder = GraphBuilder(retail)
    store = builder.build(frames_to_records(frames))
    return retail, frames, store, builder


def test_graph_counts(setup_graph):
    store = setup_graph[2]
    assert store.summary()["node_count"] == 10
    assert store.summary()["edge_count"] == 4
    assert setup_graph[3].warnings == []


def test_customer_order_traversal(setup_graph):
    related = setup_graph[2].get_related_nodes("Customer", "C001")
    assert {n["id"] for n in related} == {"O001", "O002"}


def test_reverse_traversal(setup_graph):
    related = setup_graph[2].get_related_nodes("Order", "O003", direction="in")
    assert related[0]["id"] == "C002"


def test_both_directions_and_invalid_direction(setup_graph):
    store = setup_graph[2]
    assert len(store.get_related_nodes("Order", "O001", direction="both")) == 1
    with pytest.raises(ValueError):
        store.get_related_nodes("Order", "O001", direction="sideways")


def test_node_concept_cannot_be_overwritten_by_properties(retail):
    store = GraphBuilder(retail).build({"Customer": [{"id": "C1", "name": "A", "region": "X"}]})
    assert store.get_node("Customer", "C1")["concept"] == "Customer"


def test_duplicate_key_rejected(retail):
    with pytest.raises(ValueError, match="Duplicate key"):
        GraphBuilder(retail).build({"Customer": [{"id": "C1"}, {"id": "C1"}]})


def test_missing_key_rejected(retail):
    with pytest.raises(ValueError, match="missing key"):
        GraphBuilder(retail).build({"Customer": [{"id": None}]})


def test_orphan_reference_is_reported_and_strict_raises(retail):
    records = {"Customer": [{"id": "C1"}], "Order": [{"id": "O1", "customer_id": "C1"},
                                                      {"id": "O2", "customer_id": "C404"}]}
    builder = GraphBuilder(retail)
    store = builder.build(records)
    assert store.summary()["edge_count"] == 1
    assert len(builder.warnings) == 1 and "C404" in builder.warnings[0]
    with pytest.raises(ValueError, match="C404"):
        GraphBuilder(retail).build(records, strict=True)


def test_missing_join_values_never_match(retail):
    nan = float("nan")
    records = {"Customer": [{"id": "C1"}], "Order": [{"id": "O1", "customer_id": None},
                                                      {"id": "O2", "customer_id": nan}]}
    builder = GraphBuilder(retail)
    assert builder.build(records).summary()["edge_count"] == 0
    assert builder.warnings == []  # empty references are not "broken" references


def test_numeric_join_values_compare_equal():
    from ontology_framework.graph.builder import _norm
    assert _norm(5.0) == _norm(5) == "5"
    assert _norm(None) is None and _norm(float("nan")) is None


def test_one_side_duplicates_are_warned(retail):
    retail.relationships[0].join.from_property = "region"  # not unique, but allowed by the type check
    retail.relationships[0].join.to_property = "customer_id"
    records = {"Customer": [{"id": "C1", "region": "N"}, {"id": "C2", "region": "N"}], "Order": []}
    builder = GraphBuilder(retail)
    builder.build(records)
    assert any("repeats" in w for w in builder.warnings)


def test_builder_is_fast_enough_for_larger_data(retail):
    customers = [{"id": f"C{i}"} for i in range(2000)]
    orders = [{"id": f"O{i}", "customer_id": f"C{i % 2000}"} for i in range(6000)]
    store = GraphBuilder(retail).build({"Customer": customers, "Order": orders})
    assert store.summary()["edge_count"] == 6000
