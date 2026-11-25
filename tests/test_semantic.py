from pathlib import Path

import pytest

pytest.importorskip("rapidfuzz")

from ontology_framework.ontology.loader import load_ontology  # noqa: E402
from ontology_framework.semantic.answerability import AnswerabilityChecker  # noqa: E402
from ontology_framework.semantic.pathfinder import PathFinder  # noqa: E402
from ontology_framework.semantic.resolver import TermResolver  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def onto():
    return load_ontology(ROOT / "templates/retail/ontology.yaml")


def test_alias_resolution(onto):
    r = TermResolver(onto).resolve("buyer")
    assert (r["type"], r["canonical"], r["match"]) == ("concept", "Customer", "exact")


def test_fuzzy_resolution_and_unresolved(onto):
    res = TermResolver(onto)
    fuzzy = res.resolve("custmer")
    assert fuzzy["canonical"] == "Customer" and fuzzy["match"] == "fuzzy"
    assert res.resolve("xyzzy-unrelated")["type"] is None


def test_property_names_shared_by_concepts_are_ambiguous_not_silently_picked(onto):
    r = TermResolver(onto).resolve("id")
    assert r["type"] == "ambiguous"
    assert {c["canonical"] for c in r["candidates"]} == {"Customer.id", "Order.id", "Product.id"}


def test_qualified_and_phrase_forms_resolve_property(onto):
    res = TermResolver(onto)
    assert res.resolve("Customer.region")["canonical"] == "Customer.region"
    assert res.resolve("customer region")["canonical"] == "Customer.region"
    assert res.resolve("territory")["canonical"] == "Customer.region"
    assert res.resolve("Order.id")["canonical"] == "Order.id"


def test_kinds_filter(onto):
    res = TermResolver(onto)
    assert res.resolve("sales", kinds=["metric"])["canonical"] == "Revenue"
    assert res.resolve("buyer", kinds=["metric"])["type"] is None


def test_path_finder(onto):
    pf = PathFinder(onto)
    assert pf.find_path("Customer", "Order")["concepts"] == ["Customer", "Order"]
    assert pf.find_path("Order", "Customer")["relationships"] == [{"relationship": "PLACED", "direction": "in"}]
    assert pf.find_path("Customer", "Product") is None
    assert pf.find_path("Order", "Order") == {"concepts": ["Order"], "relationships": []}


def test_answerable_concepts(onto):
    assert AnswerabilityChecker(onto).check(["Customer", "Order"])["status"] == "ANSWERABLE"


def test_readme_example_customer_region_is_answerable(onto):
    for terms in (["customer region"], ["Customer", "region"], ["Customer.region"]):
        assert AnswerabilityChecker(onto).check(terms)["status"] == "ANSWERABLE", terms


def test_metric_concept_must_be_connected(onto):
    ac = AnswerabilityChecker(onto)
    ok = ac.check(["Customer"], "Revenue")  # Revenue lives on Order, which Customer reaches via PLACED
    assert ok["status"] == "ANSWERABLE" and ok["concepts"] == ["Customer", "Order"] and len(ok["paths"]) == 1
    bad = ac.check(["Product"], "Revenue")  # Product is not connected to Order
    assert bad["status"] == "NOT_ANSWERABLE" and "No relationship path" in bad["reason"]


def test_cross_concept_metric_is_executable_and_shows_its_join_path(onto):
    r = AnswerabilityChecker(onto).check(["Customer.region"], "Revenue")
    assert r["status"] == "ANSWERABLE" and r["executable_by_metric_engine"] is True and "note" not in r
    assert r["query_paths"] == [{"metric": "Revenue", "concept": "Customer", "path": "Order <-[PLACED]- Customer",
                                 "can_filter": True, "can_group_by": True}]
    own = AnswerabilityChecker(onto).check(["Order.total"], "Revenue")
    assert own["executable_by_metric_engine"] is True and "query_paths" not in own


def test_ambiguous_join_path_is_not_executable_until_disambiguated():
    from ontology_framework.ontology.models import OntologyDefinition
    o = OntologyDefinition.model_validate({
        "ontology": "two_routes",
        "concepts": [{"name": "Customer", "properties": [{"name": "id", "key": True}, {"name": "city"}]},
                     {"name": "Order", "properties": [{"name": "id", "key": True}, {"name": "b"}, {"name": "s"},
                                                      {"name": "total", "type": "number"}]}],
        "relationships": [
            {"name": "BILLED_TO", "from": "Customer", "to": "Order", "join": {"from_property": "id", "to_property": "b"}},
            {"name": "SHIPPED_TO", "from": "Customer", "to": "Order", "join": {"from_property": "id", "to_property": "s"}}],
        "metrics": [{"name": "Revenue", "concept": "Order", "aggregation": "SUM", "property": "total"}]})
    r = AnswerabilityChecker(o).check(["Customer.city"], "Revenue")
    assert r["status"] == "ANSWERABLE" and r["executable_by_metric_engine"] is False
    assert "Ambiguous" in r["note"] and "via" in r["note"]


def test_metric_as_term_and_synonyms(onto):
    r = AnswerabilityChecker(onto).check(["buyer", "sales"])
    assert r["status"] == "ANSWERABLE" and r["concepts"] == ["Customer", "Order"]


def test_unknown_ambiguous_and_empty(onto):
    ac = AnswerabilityChecker(onto)
    assert ac.check(["Spaceship"])["status"] == "NOT_ANSWERABLE"
    assert ac.check(["Customer"], "NoSuchMetric")["reason"].startswith("Metric")
    amb = ac.check(["id"])
    assert amb["status"] == "AMBIGUOUS" and amb["ambiguous"][0]["input"] == "id"
    assert ac.check([])["status"] == "NOT_ANSWERABLE"
    assert ac.check(["Customer", "Product"])["status"] == "NOT_ANSWERABLE"
