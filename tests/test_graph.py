from pathlib import Path
import pytest
from ontology_framework.ontology.loader import load_ontology
from ontology_framework.adapters.csv_adapter import load_csv_sources
from ontology_framework.graph.builder import GraphBuilder

ROOT = Path(__file__).resolve().parents[1]

@pytest.fixture
def setup_graph():
    ontology = load_ontology(ROOT / "templates/retail/ontology.yaml")
    frames = load_csv_sources(ontology, ROOT / "examples/retail")
    store = GraphBuilder(ontology).build({k: v.to_dict(orient="records") for k, v in frames.items()})
    return ontology, frames, store

def test_graph_counts(setup_graph):
    _, _, store = setup_graph
    assert store.summary()["node_count"] == 10
    assert store.summary()["edge_count"] == 4

def test_customer_order_traversal(setup_graph):
    _, _, store = setup_graph
    related = store.get_related_nodes("Customer", "C001")
    assert {n["id"] for n in related} == {"O001", "O002"}

def test_reverse_traversal(setup_graph):
    _, _, store = setup_graph
    related = store.get_related_nodes("Order", "O003", direction="in")
    assert related[0]["id"] == "C002"

def test_duplicate_key_rejected():
    ontology = load_ontology(ROOT / "templates/retail/ontology.yaml")
    records = {"Customer": [{"id": "C1"}, {"id": "C1"}]}
    with pytest.raises(ValueError, match="Duplicate key"):
        GraphBuilder(ontology).build(records)
