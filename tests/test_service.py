from pathlib import Path

import pytest

pytest.importorskip("rapidfuzz")
pytest.importorskip("duckdb")

from ontology_framework.service import OntologyService, parse_json_list  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def svc():
    return OntologyService.from_paths(ROOT / "templates/retail/ontology.yaml", ROOT / "examples/retail")


def test_overview(svc):
    o = svc.overview()
    assert o["ontology"] == "retail" and o["graph"]["node_count"] == 10 and o["data_warnings"] == []


def test_list_tools(svc):
    assert [c["name"] for c in svc.list_concepts()] == ["Customer", "Order", "Product"]
    revenue = svc.list_metrics()[0]
    assert revenue["name"] == "Revenue" and "total" in revenue["filterable_properties"]


def test_get_concept_accepts_synonyms_and_reports_unknown(svc):
    assert svc.get_concept("buyer")["name"] == "Customer"
    assert svc.get_concept("spaceship")["error"] == "Concept not found"
    assert svc.get_concept("id")["error"] == "Concept not found"  # a property, and ambiguous


def test_relationships_accept_synonyms(svc):
    assert [r["name"] for r in svc.get_relationships("buyer")] == ["PLACED"]
    assert svc.get_relationships("Product") == []
    assert "error" in svc.get_relationships("spaceship")
    assert len(svc.get_relationships()) == 1


def test_find_path_resolves_synonyms(svc):
    p = svc.find_path("buyer", "purchase")
    assert p["found"] and p["concepts"] == ["Customer", "Order"]
    assert svc.find_path("Customer", "Product")["found"] is False
    assert "error" in svc.find_path("Customer", "spaceship")
    assert "ambiguous" in svc.find_path("id", "Order")["error"]


def test_get_metric_with_synonym_filters_and_errors(svc):
    assert svc.get_metric("sales")["value"] == 15200
    assert svc.get_metric("Revenue", [{"property": "total", "operator": ">", "value": 3000}])["value"] == 12700
    assert "not defined" in svc.get_metric("Revenue", [{"property": "colour", "operator": "=", "value": "x"}])["error"]
    assert svc.get_metric("Profit")["metrics"] == ["Revenue", "OrderCount", "CustomerCount"]


def test_check_answerable_region_question(svc):
    r = svc.check_answerable(["customer region"], "Revenue")
    assert r["status"] == "ANSWERABLE" and r["executable_by_metric_engine"] is True


def test_query_graph(svc):
    assert {n["id"] for n in svc.query_graph("buyer", "C001")} == {"O001", "O002"}
    assert svc.query_graph("Order", "O003", "in")[0]["id"] == "C002"
    assert svc.query_graph("Customer", "C001", "out", "made")[0]["concept"] == "Order"
    assert "No Customer" in svc.query_graph("Customer", "C404")["error"]
    assert "direction" in svc.query_graph("Customer", "C001", "up")["error"]
    assert "not a relationship" in svc.query_graph("Customer", "C001", "out", "nope")["error"]


def test_results_are_json_serialisable(svc):
    import json
    json.dumps([svc.overview(), svc.query_graph("Customer", "C001"), svc.find_path("Customer", "Order")])


def test_strict_mode_refuses_broken_data(tmp_path):
    (tmp_path / "customers.csv").write_text("id,name,region\nC1,A,N\n")
    (tmp_path / "orders.csv").write_text("id,customer_id,date,total\nO1,C9,2026-01-01,10\n")
    (tmp_path / "products.csv").write_text("id,name,price\nP1,x,1\n")
    lenient = OntologyService.from_paths(ROOT / "templates/retail/ontology.yaml", tmp_path)
    assert any("C9" in w for w in lenient.overview()["data_warnings"])
    with pytest.raises(ValueError, match="C9"):
        OntologyService.from_paths(ROOT / "templates/retail/ontology.yaml", tmp_path, strict=True)


def test_parse_json_list():
    assert parse_json_list("[1]", "x") == [1]
    with pytest.raises(ValueError, match="valid JSON"):
        parse_json_list("{", "x")
    with pytest.raises(ValueError, match="JSON list"):
        parse_json_list("{}", "x")
