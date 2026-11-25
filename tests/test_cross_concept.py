"""Phase 5: cross-concept filtering, grouping and aggregation, driven entirely by the ontology."""
import json
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("duckdb")

from ontology_framework import cli  # noqa: E402
from ontology_framework.adapters.csv_adapter import load_csv_sources  # noqa: E402
from ontology_framework.metrics.engine import MetricEngine  # noqa: E402
from ontology_framework.ontology.loader import load_ontology  # noqa: E402
from ontology_framework.ontology.models import MetricDefinition, OntologyDefinition  # noqa: E402
from ontology_framework.query import PlanningError  # noqa: E402
from ontology_framework.service import OntologyService  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def f(prop, op, value, **kw):
    return {"property": prop, "operator": op, "value": value, **kw}


def engine_for(domain, *extra_metrics, frames=None):
    o = load_ontology(ROOT / f"templates/{domain}/ontology.yaml")
    o = o.model_copy(update={"metrics": [*o.metrics, *[MetricDefinition(**m) for m in extra_metrics]]})
    return MetricEngine(o, frames or load_csv_sources(o, ROOT / f"examples/{domain}"))


def groups(result, *labels):
    return {tuple(g[label] for label in labels) if len(labels) > 1 else g[labels[0]]: g["value"]
            for g in result["groups"]}


CUSTOMER_COUNT = dict(name="CustomerCount", concept="Customer", aggregation="COUNT")
STUDENT_COUNT = dict(name="StudentCount", concept="Student", aggregation="COUNT")


@pytest.fixture(scope="module")
def retail():
    return engine_for("retail", CUSTOMER_COUNT)


@pytest.fixture(scope="module")
def education():
    return engine_for("education", STUDENT_COUNT)


# ---------------------------------------------------------- acceptance test
def test_total_revenue_generated_by_customers_in_punjab(retail):
    """Customer.region = Punjab -> PLACED -> Order -> SUM(total) = 5000 + 2500 + 4200."""
    r = retail.execute("Revenue", [f("Customer.region", "=", "Punjab")])
    assert r["value"] == 11700
    assert r["plan"]["filters"][0]["path"] == "Order <-[PLACED]- Customer"
    assert "Customer.region = 'Punjab'" in " ".join(r["plan"]["explanation"])


def test_acceptance_through_the_service_with_synonyms():
    svc = OntologyService.from_paths(ROOT / "templates/retail/ontology.yaml", ROOT / "examples/retail")
    for ref in ("Customer.region", "territory", "customer region", "region"):
        assert svc.get_metric("sales", [f(ref, "=", "Punjab")])["value"] == 11700
    assert svc.get_metric("Revenue", [f("region", "=", "Sindh")])["value"] == 3500


# ----------------------------------------------------- filtering and grouping
def test_related_and_own_filters_combine(retail):
    r = retail.execute("Revenue", [f("Customer.region", "=", "Punjab"), f("total", ">", 4500)])
    assert r["value"] == 5000  # only O001


def test_contains_and_not_equal_on_a_related_property(retail):
    assert retail.execute("Revenue", [f("Customer.name", "contains", "ali")])["value"] == 7500
    assert retail.execute("Revenue", [f("Customer.region", "!=", "Punjab")])["value"] == 3500


def test_related_filter_matching_nothing_gives_none(retail):
    assert retail.execute("Revenue", [f("Customer.region", "=", "Balochistan")])["value"] is None


def test_revenue_by_customer_region(retail):
    r = retail.execute("Revenue", group_by=["Customer.region"])
    assert groups(r, "Customer.region") == {"Punjab": 11700, "Sindh": 3500}
    assert sum(g["value"] for g in r["groups"]) == retail.execute("Revenue")["value"]


def test_group_by_with_a_filter_on_the_same_and_on_another_property(retail):
    r = retail.execute("Revenue", [f("total", ">=", 3500)], ["territory"])
    assert groups(r, "Customer.region") == {"Punjab": 9200, "Sindh": 3500}


# ------------------------------------- correctness: no double counting (fan-out)
def test_one_to_many_filter_counts_each_row_once(retail):
    """C001 has two orders over 1000; a plain join would count C001 twice."""
    assert retail.execute("CustomerCount", [f("Order.total", ">", 1000)])["value"] == 3
    assert retail.execute("CustomerCount", [f("Order.total", ">", 4000)])["value"] == 2


def test_filters_on_the_same_related_concept_must_hold_on_the_same_row(retail):
    """C001 has an order over 4000 (O001, Jan 5) and an order from Jan 8 on (O002), but no single order that is
    both. Only C003 (O004: 4200 on Jan 12) qualifies."""
    r = retail.execute("CustomerCount", [f("Order.total", ">", 4000), f("Order.date", ">=", "2026-01-08")])
    assert r["value"] == 1


def test_grouping_along_a_to_many_path_is_refused(retail):
    with pytest.raises(PlanningError, match="would be counted in several groups|overstated"):
        retail.execute("CustomerCount", group_by=["Order.date"])


# ------------------------------------------------------------ multi-hop paths
def test_two_hop_filter_through_a_link_concept(education):
    assert education.execute("StudentCount", [f("Course.title", "=", "Databases")])["value"] == 2
    assert education.execute("StudentCount", [f("Course.title", "=", "Machine Learning")])["value"] == 3
    both = education.execute("StudentCount", [f("Course.title", "=", "Databases"), f("program", "=", "Data Science")])
    assert both["value"] == 1  # S001 only


def test_several_related_concepts_in_one_question(education):
    r = education.execute("EnrollmentCount", [f("Student.program", "=", "Data Science"),
                                              f("Course.title", "=", "Machine Learning")])
    assert r["value"] == 2  # E001, E003
    assert [h["path"] for h in r["plan"]["filters"]] == ["Enrollment <-[HAS_ENROLLMENT]- Student",
                                                          "Enrollment <-[FOR_COURSE]- Course"]


def test_grouping_by_one_and_by_two_related_properties(education):
    by_program = education.execute("EnrollmentCount", group_by=["Student.program"])
    assert groups(by_program, "Student.program") == {"Data Science": 5, "Software Engineering": 3}
    by_course = education.execute("EnrollmentCount", group_by=["Course.title"])
    assert groups(by_course, "Course.title") == {"Machine Learning": 3, "Databases": 2, "Statistics": 3}
    both = education.execute("EnrollmentCount", group_by=["Student.program", "Course.title"])
    table = groups(both, "Student.program", "Course.title")
    assert table[("Data Science", "Statistics")] == 2 and sum(table.values()) == 8


def test_healthcare_domain_uses_the_same_framework_code():
    h = engine_for("healthcare")
    assert h.execute("AppointmentCount", [f("Patient.city", "=", "Lahore")])["value"] == 4
    assert h.execute("AppointmentCount", [f("Patient.city", "=", "Lahore"), f("status", "=", "completed")])["value"] == 2
    assert groups(h.execute("AppointmentCount", group_by=["Patient.city"]), "Patient.city") == {
        "Islamabad": 2, "Karachi": 1, "Lahore": 4}


# ------------------------------------------------------------- data edge cases
def test_orphan_rows_fall_into_a_null_group_instead_of_vanishing():
    o = load_ontology(ROOT / "templates/retail/ontology.yaml")
    frames = load_csv_sources(o, ROOT / "examples/retail")
    extra = pd.DataFrame([{"id": "O999", "customer_id": "C999", "date": pd.Timestamp("2026-02-01"), "total": 100.0}])
    frames["Order"] = pd.concat([frames["Order"], extra], ignore_index=True)
    r = MetricEngine(o, frames).execute("Revenue", group_by=["Customer.region"])
    assert groups(r, "Customer.region") == {"Punjab": 11700, "Sindh": 3500, None: 100}
    assert r["groups"][-1]["Customer.region"] is None  # NULL sorts last


def test_missing_data_for_a_needed_concept_is_reported():
    o = load_ontology(ROOT / "templates/retail/ontology.yaml")
    frames = load_csv_sources(o, ROOT / "examples/retail")
    del frames["Customer"]
    with pytest.raises(ValueError, match="No loaded data for concept 'Customer'"):
        MetricEngine(o, frames).execute("Revenue", [f("Customer.region", "=", "Punjab")])


def test_data_that_breaks_declared_cardinality_fails_loudly_instead_of_double_counting():
    o = OntologyDefinition.model_validate({
        "ontology": "dirty",
        "concepts": [
            {"name": "A", "properties": [{"name": "id", "key": True}, {"name": "k"}]},
            {"name": "B", "properties": [{"name": "id", "key": True}, {"name": "k"}, {"name": "label"}]}],
        "relationships": [{"name": "R", "from": "B", "to": "A", "cardinality": "one-to-many",
                           "join": {"from_property": "k", "to_property": "k"}}],
        "metrics": [{"name": "ACount", "concept": "A", "aggregation": "COUNT"}]})
    frames = {"A": pd.DataFrame({"id": ["a1", "a2"], "k": ["x", "y"]}),
              "B": pd.DataFrame({"id": ["b1", "b2", "b3"], "k": ["x", "x", "y"], "label": ["L1", "L2", "L3"]})}
    with pytest.raises(ValueError, match="breaks the declared cardinality"):
        MetricEngine(o, frames).execute("ACount", group_by=["B.label"])


# -------------------------------------------------------------- ambiguous paths
def two_route_engine():
    o = OntologyDefinition.model_validate({
        "ontology": "two_routes",
        "concepts": [
            {"name": "Customer", "properties": [{"name": "id", "key": True}, {"name": "city"}]},
            {"name": "Order", "properties": [{"name": "id", "key": True}, {"name": "billing_id"},
                                             {"name": "shipping_id"}, {"name": "total", "type": "number"}]}],
        "relationships": [
            {"name": "BILLED_TO", "from": "Customer", "to": "Order", "cardinality": "one-to-many",
             "join": {"from_property": "id", "to_property": "billing_id"}},
            {"name": "SHIPPED_TO", "from": "Customer", "to": "Order", "cardinality": "one-to-many",
             "join": {"from_property": "id", "to_property": "shipping_id"}}],
        "metrics": [{"name": "Revenue", "concept": "Order", "aggregation": "SUM", "property": "total"}]})
    frames = {"Customer": pd.DataFrame({"id": ["c1", "c2"], "city": ["Lahore", "Karachi"]}),
              "Order": pd.DataFrame({"id": ["o1", "o2"], "billing_id": ["c1", "c1"], "shipping_id": ["c2", "c1"],
                                     "total": [10.0, 5.0]})}
    return MetricEngine(o, frames)


def test_ambiguous_path_requires_via_and_via_changes_the_answer():
    e = two_route_engine()
    with pytest.raises(PlanningError, match="Ambiguous"):
        e.execute("Revenue", [f("Customer.city", "=", "Lahore")])
    assert e.execute("Revenue", [f("Customer.city", "=", "Lahore", via=["BILLED_TO"])])["value"] == 15
    assert e.execute("Revenue", [f("Customer.city", "=", "Lahore", via=["SHIPPED_TO"])])["value"] == 5
    by_ship = e.execute("Revenue", group_by=[{"property": "Customer.city", "via": ["SHIPPED_TO"]}])
    assert groups(by_ship, "Customer.city") == {"Karachi": 10, "Lahore": 5}


# ---------------------------------------------------------------------- safety
@pytest.mark.parametrize("value", ["Punjab' OR '1'='1", "'; DROP TABLE source_data; --", "%", "\\"])
def test_hostile_filter_values_are_only_ever_data(retail, value):
    assert retail.execute("Revenue", [f("Customer.region", "=", value)])["value"] is None
    assert retail.execute("Revenue")["value"] == 15200


@pytest.mark.parametrize("bad,message", [
    (f("Customer.nonexistent", "=", "x"), "not defined"),
    (f("Product.name", "=", "Laptop"), "No relationship path between Order and Product"),
    (f("Customer.region", "LIKE", "x"), "Unsupported filter operator"),
    (f("name", "=", "x"), "ambiguous"),
    (f("Order.total", ">", "abc"), "not a number"),
])
def test_invalid_cross_concept_requests_are_rejected_before_execution(retail, bad, message):
    with pytest.raises(PlanningError, match=message):
        retail.execute("Revenue", [bad])


# ------------------------------------------------------------ service and CLI
@pytest.fixture(scope="module")
def svc():
    return OntologyService.from_paths(ROOT / "templates/retail/ontology.yaml", ROOT / "examples/retail")


def test_service_reports_planning_problems_as_error_objects(svc):
    assert "No relationship path" in svc.get_metric("Revenue", [f("Product.name", "=", "Laptop")])["error"]
    assert "No relationship path" in svc.get_metric("Revenue", group_by=["Product.name"])["error"]
    r = svc.get_metric("Revenue", group_by=["Customer.region"])
    assert json.loads(json.dumps(r))["groups"][0] == {"Customer.region": "Punjab", "value": 11700}


def test_list_metrics_tells_agents_what_they_can_filter_and_group_by(svc):
    related = svc.list_metrics()[0]["related_properties"]
    assert related == [{"concept": "Customer", "path": "Order <-[PLACED]- Customer", "can_group_by": True,
                        "properties": ["id", "name", "region"]}]  # Product is unreachable, so it is not offered


def test_check_answerable_agrees_with_what_get_metric_can_execute(svc):
    check = svc.check_answerable(["customer region"], "Revenue")
    assert check["executable_by_metric_engine"] is True and check["query_paths"][0]["can_group_by"] is True
    assert svc.get_metric("Revenue", [f("customer region", "=", "Punjab")])["value"] == 11700


def test_cli_runs_the_acceptance_question(capsys):
    code = cli.main(["demo", "--domain", "retail", "--metric", "Revenue", "--filter", "Customer.region=Punjab"])
    out = capsys.readouterr().out
    assert code == 0 and "'value': 11700" in out and "Plan:" in out and "PLACED" in out
    code = cli.main(["demo", "--domain", "retail", "--metric", "Revenue", "--group-by", "Customer.region"])
    out = capsys.readouterr().out
    assert code == 0 and "{'Customer.region': 'Punjab', 'value': 11700}" in out and "Group by Customer.region" in out
