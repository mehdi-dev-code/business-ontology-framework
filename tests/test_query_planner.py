"""Planner tests: pure reasoning over the ontology, no data and no SQL."""
import json
from pathlib import Path

import pytest

from ontology_framework.ontology.loader import load_ontology
from ontology_framework.ontology.models import MetricDefinition, OntologyDefinition
from ontology_framework.query import PlanningError, QueryPlanner

ROOT = Path(__file__).resolve().parents[1]


def onto(domain, *extra_metrics):
    o = load_ontology(ROOT / f"templates/{domain}/ontology.yaml")
    return o.model_copy(update={"metrics": [*o.metrics, *[MetricDefinition(**m) for m in extra_metrics]]})


def f(prop, op, value, **kw):
    return {"property": prop, "operator": op, "value": value, **kw}


CUSTOMER_COUNT = dict(name="CustomerCount", concept="Customer", aggregation="COUNT")
STUDENT_COUNT = dict(name="StudentCount", concept="Student", aggregation="COUNT")


@pytest.fixture(scope="module")
def retail():
    return QueryPlanner(onto("retail", CUSTOMER_COUNT))


# ------------------------------------------------------------- path discovery
def test_discovers_customer_to_order_path_from_the_ontology(retail):
    plan = retail.plan("Revenue", [f("Customer.region", "=", "Punjab")])
    assert plan.base_concept == "Order"
    path = plan.conditions[0].path
    assert path.describe() == "Order <-[PLACED]- Customer"
    assert path.relationships == ["PLACED"] and path.hops[0].direction == "in"
    assert (path.hops[0].from_property, path.hops[0].to_property) == ("customer_id", "id")
    assert path.to_one is True


def test_walking_the_relationship_as_declared_is_to_many(retail):
    plan = retail.plan("CustomerCount", [f("Order.total", ">", 1)])
    path = plan.conditions[0].path
    assert path.describe() == "Customer -[PLACED]-> Order"
    assert path.hops[0].direction == "out" and path.to_one is False
    assert (path.hops[0].from_property, path.hops[0].to_property) == ("id", "customer_id")


def test_own_concept_property_needs_no_join(retail):
    plan = retail.plan("Revenue", [f("total", ">", 3000)])
    assert plan.conditions[0].path.hops == () and plan.concepts() == ["Order"]


def test_multi_hop_path_through_a_link_concept():
    p = QueryPlanner(onto("education", STUDENT_COUNT))
    plan = p.plan("StudentCount", [f("Course.title", "=", "Databases")])
    path = plan.conditions[0].path
    assert path.relationships == ["HAS_ENROLLMENT", "FOR_COURSE"]
    assert [h.direction for h in path.hops] == ["out", "in"]
    assert plan.concepts() == ["Student", "Enrollment", "Course"]


def test_no_path_is_reported(retail):
    with pytest.raises(PlanningError, match="No relationship path between Order and Product"):
        retail.plan("Revenue", [f("Product.name", "=", "Laptop")])


# ------------------------------------------------------------ property terms
@pytest.mark.parametrize("ref", ["Customer.region", "customer region", "territory", "location", "region", "Region"])
def test_property_references_resolve_to_the_same_property(retail, ref):
    c = retail.plan("Revenue", [f(ref, "=", "Punjab")]).conditions[0]
    assert c.label() == "Customer.region"


def test_own_property_wins_over_other_concepts(retail):
    assert retail.plan("Revenue", [f("id", "=", "O001")]).conditions[0].label() == "Order.id"


def test_ambiguous_property_is_rejected_not_guessed(retail):
    with pytest.raises(PlanningError, match="ambiguous.*Customer.name.*Product.name"):
        retail.plan("Revenue", [f("name", "=", "x")])


@pytest.mark.parametrize("ref", ["regoin", 'total" OR 1=1 --', "", None, "no_such_property"])
def test_no_fuzzy_guessing_and_no_unknown_properties(retail, ref):
    with pytest.raises(PlanningError, match="not defined"):
        retail.plan("Revenue", [f(ref, "=", "x")])


# -------------------------------------------------------- validation of input
def test_operator_and_value_are_validated_before_execution(retail):
    with pytest.raises(PlanningError, match="Unsupported filter operator"):
        retail.plan("Revenue", [f("Customer.region", "; DROP TABLE x", "a")])
    with pytest.raises(PlanningError, match="not a number"):
        retail.plan("CustomerCount", [f("Order.total", ">", "abc")])
    with pytest.raises(PlanningError, match="not a valid date"):
        retail.plan("CustomerCount", [f("Order.date", ">", "not-a-date")])
    with pytest.raises(PlanningError, match="must be an object"):
        retail.plan("Revenue", ["total>3"])
    with pytest.raises(PlanningError, match="Unknown metric"):
        retail.plan("Profit")


# --------------------------------------------------------------- group by
def test_group_by_related_property_along_a_to_one_path(retail):
    plan = retail.plan("Revenue", group_by=["Customer.region"])
    assert plan.group_by[0].label() == "Customer.region" and plan.group_by[0].path.to_one


def test_group_by_own_property_is_allowed(retail):
    assert retail.plan("Revenue", group_by=["date"]).group_by[0].path.hops == ()


def test_group_by_a_to_many_property_is_refused_with_an_explanation(retail):
    with pytest.raises(PlanningError, match="one-to-many.*overstated"):
        retail.plan("CustomerCount", group_by=["Order.date"])


# ------------------------------------------------------ grouping of filters
def test_filters_on_the_same_concept_share_one_exists(retail):
    plan = retail.plan("CustomerCount", [f("Order.total", ">", 1000), f("Order.date", ">=", "2026-01-08")])
    groups = plan.filter_groups()
    assert len(groups) == 1 and len(groups[0][1]) == 2


def test_filters_on_different_concepts_stay_separate():
    p = QueryPlanner(onto("education", dict(name="EnrollmentCount2", concept="Enrollment", aggregation="COUNT")))
    plan = p.plan("EnrollmentCount", [f("Student.program", "=", "Data Science"), f("Course.title", "=", "Databases")])
    assert len(plan.filter_groups()) == 2


# ------------------------------------------------- ambiguity between paths
def two_route_ontology():
    return OntologyDefinition.model_validate({
        "ontology": "two_routes",
        "concepts": [
            {"name": "Customer", "properties": [{"name": "id", "key": True}, {"name": "city"}]},
            {"name": "Order", "properties": [{"name": "id", "key": True}, {"name": "billing_id"},
                                             {"name": "shipping_id"}, {"name": "total", "type": "number"}]},
        ],
        "relationships": [
            {"name": "BILLED_TO", "from": "Customer", "to": "Order", "cardinality": "one-to-many",
             "join": {"from_property": "id", "to_property": "billing_id"}},
            {"name": "SHIPPED_TO", "from": "Customer", "to": "Order", "cardinality": "one-to-many",
             "join": {"from_property": "id", "to_property": "shipping_id"}},
        ],
        "metrics": [{"name": "Revenue", "concept": "Order", "aggregation": "SUM", "property": "total"}],
    })


def test_two_equally_short_paths_must_be_disambiguated_with_via():
    p = QueryPlanner(two_route_ontology())
    with pytest.raises(PlanningError, match="Ambiguous: 2 equally short paths.*BILLED_TO.*SHIPPED_TO"):
        p.plan("Revenue", [f("Customer.city", "=", "Lahore")])
    plan = p.plan("Revenue", [f("Customer.city", "=", "Lahore", via=["shipped_to"])])
    assert plan.conditions[0].path.relationships == ["SHIPPED_TO"]
    plan = p.plan("Revenue", group_by=[{"property": "Customer.city", "via": "BILLED_TO"}])
    assert plan.group_by[0].path.relationships == ["BILLED_TO"]


def test_unknown_via_is_rejected():
    with pytest.raises(PlanningError, match="unknown relationship 'NOPE'"):
        QueryPlanner(two_route_ontology()).plan("Revenue", [f("Customer.city", "=", "x", via=["NOPE"])])


# ------------------------------------------------------------ explanation
def test_plan_explains_its_reasoning_and_is_json_serialisable(retail):
    plan = retail.plan("Revenue", [f("Customer.region", "=", "Punjab")])
    d = json.loads(json.dumps(plan.to_dict()))
    assert d["base_concept"] == "Order" and d["filters"][0]["path"] == "Order <-[PLACED]- Customer"
    text = " ".join(d["explanation"])
    assert "SUM(Order.total)" in text and "Customer.region = 'Punjab'" in text and "PLACED" in text
