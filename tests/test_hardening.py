"""v1.3.2: same-row semantics for filters through a shared concept, input validation, `in`, explain_only."""
from pathlib import Path

import pytest

pytest.importorskip("rapidfuzz")

from ontology_framework.ontology.loader import load_ontology  # noqa: E402
from ontology_framework.query import PlanningError, QueryPlanner  # noqa: E402
from ontology_framework.query.values import prepare_value  # noqa: E402
from ontology_framework.service import OntologyService, normalise_group_by  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def f(prop, op, value, **kw):
    return {"property": prop, "operator": op, "value": value, **kw}


@pytest.fixture(scope="module")
def edu_planner():
    return QueryPlanner(load_ontology(ROOT / "templates/education/ontology.yaml"))


@pytest.fixture(scope="module")
def retail_planner():
    return QueryPlanner(load_ontology(ROOT / "templates/retail/ontology.yaml"))


# ---- filter tree: filters that share a hop share one related row -------------------------------------
def test_filters_sharing_a_hop_share_one_node(edu_planner):
    plan = edu_planner.plan("StudentCount", [f("Enrollment.grade", "=", "A"), f("Course.title", "=", "Databases")])
    root = plan.filter_tree()
    assert root.conditions == [] and [c.concept for c in root.children] == ["Enrollment"]
    enrollment = root.children[0]
    assert [c.property for c in enrollment.conditions] == ["grade"]
    assert [c.concept for c in enrollment.children] == ["Course"]
    assert any("same Enrollment row" in line for line in plan.explain())


def test_independent_branches_stay_independent(retail_planner):
    plan = retail_planner.plan("Revenue", [f("total", ">", 1), f("Customer.region", "=", "Punjab")])
    root = plan.filter_tree()
    assert [c.property for c in root.conditions] == ["total"] and [c.concept for c in root.children] == ["Customer"]
    assert not any("same" in line for line in plan.explain())


def test_two_filters_on_one_concept_share_a_node(retail_planner):
    plan = retail_planner.plan("CustomerCount", [f("Order.total", ">", 1), f("Order.date", ">=", "2026-01-01")])
    node = plan.filter_tree().children[0]
    assert len(plan.filter_tree().children) == 1 and len(node.conditions) == 2


# ---- value validation ------------------------------------------------------------------------------
@pytest.mark.parametrize("ptype,op,value,message", [
    ("string", "=", None, "needs a value"),
    ("string", "=", ["a"], "use operator 'in'"),
    ("string", "=", {"a": 1}, "single value"),
    ("string", "in", "a", "non-empty list"),
    ("string", "in", [], "non-empty list"),
    ("string", "in", ["x"] * 101, "at most 100"),
    ("boolean", "=", "maybe", "not a boolean"),
    ("number", "=", True, "not a boolean"),
    ("number", ">", "abc", "not a number"),
    ("date", ">", "nope", "not a valid date"),
])
def test_bad_values_are_rejected_with_clear_messages(ptype, op, value, message):
    with pytest.raises(ValueError, match=message):
        prepare_value(ptype, op, value)


def test_good_values():
    assert prepare_value("string", "=", 5) == ("?", "5")                      # strings compare as text
    assert prepare_value("boolean", "=", "TRUE") == ("?", True)
    assert prepare_value("string", "in", ["a", "b"]) == ("?, ?", ["a", "b"])
    assert prepare_value("date", "in", ["2026-1-5"]) == ("CAST(? AS DATE)", ["2026-01-05"])
    assert prepare_value("number", "in", ["1", 2.5]) == ("?, ?", [1, 2.5])


def test_missing_value_key_is_a_planning_error(retail_planner):
    with pytest.raises(PlanningError, match="needs a value"):
        retail_planner.plan("Revenue", [{"property": "Customer.region", "operator": "="}])


# ---- qualified synonyms ----------------------------------------------------------------------------
@pytest.mark.parametrize("ref", ["Customer.region", "buyer.region", "client.territory", "Customer.location", "territory", "region"])
def test_every_spelling_of_a_related_property_resolves(retail_planner, ref):
    plan = retail_planner.plan("Revenue", [f(ref, "=", "Punjab")])
    assert plan.conditions[0].label() == "Customer.region"


def test_typos_and_unknown_qualifiers_still_fail(retail_planner):
    for ref in ("buyer.regon", "Custmer.region", "stranger.region", "regon"):
        with pytest.raises(PlanningError, match="not defined"):
            retail_planner.plan("Revenue", [f(ref, "=", "x")])


# ---- through the service (needs DuckDB) -------------------------------------------------------------
duckdb = pytest.importorskip("duckdb")


@pytest.fixture(scope="module")
def edu():
    return OntologyService.from_paths(ROOT / "templates/education/ontology.yaml", ROOT / "examples/education")


@pytest.fixture(scope="module")
def retail():
    return OntologyService.from_paths(ROOT / "templates/retail/ontology.yaml", ROOT / "examples/retail")


def test_students_with_an_A_in_databases_is_one_not_two(edu):
    """S001 has an A in Machine Learning and a B in Databases: must NOT match 'an A in Databases'."""
    both = edu.get_metric("StudentCount", [f("Enrollment.grade", "=", "A"), f("Course.title", "=", "Databases")])
    assert both["value"] == 1  # only S003 (E005)
    assert edu.get_metric("StudentCount", [f("Course.title", "=", "Databases")])["value"] == 2
    assert edu.get_metric("StudentCount", [f("Enrollment.grade", "=", "A")])["value"] == 3
    assert edu.get_metric("StudentCount", [f("Enrollment.grade", "=", "A"), f("Course.title", "=", "Machine Learning")])["value"] == 1  # S001 only
    assert edu.get_metric("StudentCount", [f("Enrollment.grade", "=", "C"), f("Course.title", "=", "Statistics")])["value"] == 1       # S003 only
    assert edu.get_metric("StudentCount", [f("Enrollment.grade", "=", "C"), f("Course.title", "=", "Databases")])["value"] is not None
    assert edu.get_metric("StudentCount", [f("Enrollment.grade", "=", "C"), f("Course.title", "=", "Databases")])["value"] == 0


def test_same_row_rule_with_group_by_and_own_filters(edu):
    r = edu.get_metric("StudentCount", [f("program", "=", "Data Science"), f("Enrollment.grade", "=", "A"),
                                        f("Course.title", "=", "Machine Learning")])
    assert r["value"] == 1  # S001 (S002 got a B in ML)
    r = edu.get_metric("EnrollmentCount", [f("Course.title", "in", ["Databases", "Statistics"])], ["Student.program"])
    assert {g["Student.program"]: g["value"] for g in r["groups"]} == {"Data Science": 3, "Software Engineering": 2}


def test_in_operator(retail):
    assert retail.get_metric("Revenue", [f("Customer.region", "in", ["Punjab", "Sindh"])])["value"] == 15200
    assert retail.get_metric("Revenue", [f("Customer.region", "in", ["Sindh"])])["value"] == 3500
    assert retail.get_metric("Revenue", [f("Customer.region", "in", ["Atlantis"])])["value"] is None
    assert retail.get_metric("Revenue", [f("total", "in", [5000, "2500"]), f("Customer.region", "=", "Punjab")])["value"] == 7500


def test_bad_inputs_come_back_as_error_objects_not_exceptions(retail):
    for bad in ([{"property": "Customer.region", "operator": "="}],
                [f("Customer.region", "=", ["Punjab", "Sindh"])],
                [f("Customer.region", "in", "Punjab")]):
        r = retail.get_metric("Revenue", bad)
        assert "error" in r and "value" not in r, bad


def test_string_property_given_a_number_is_compared_as_text(retail):
    assert retail.get_metric("Revenue", [f("Customer.name", "=", 5)])["value"] is None


def test_engine_wraps_database_errors(retail, monkeypatch):
    monkeypatch.setattr(type(retail.metrics), "_compile", lambda self, plan, tables: ("SELECT nonsense FROM nowhere", [], None))
    r = retail.get_metric("Revenue")
    assert "could not be executed" in r["error"]


def test_explain_only_returns_the_plan_without_running(retail):
    r = retail.get_metric("Revenue", [f("buyer.territory", "=", "Punjab")], explain_only=True)
    assert "value" not in r and r["plan"]["filters"][0]["path"] == "Order <-[PLACED]- Customer"
    assert "error" in retail.get_metric("Revenue", [f("Product.name", "=", "x")], explain_only=True)


def test_group_by_may_arrive_as_json_text(retail):
    assert normalise_group_by('["Customer.region"]') == ["Customer.region"]
    assert normalise_group_by([]) is None and normalise_group_by(None) is None
    r = retail.get_metric("Revenue", group_by='["Customer.region"]')
    assert {g["Customer.region"]: g["value"] for g in r["groups"]} == {"Punjab": 11700, "Sindh": 3500}
    assert "error" in retail.get_metric("Revenue", group_by="not json")


def test_templates_ship_count_metrics_so_related_questions_work_out_of_the_box(retail, edu):
    assert retail.get_metric("CustomerCount", [f("Order.total", ">", 2000)])["value"] == 3  # not 4 orders
    assert retail.get_metric("number of customers")["value"] == 3
    assert edu.get_metric("StudentCount")["value"] == 3
