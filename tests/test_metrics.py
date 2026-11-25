from pathlib import Path

import pytest

pytest.importorskip("duckdb")

from ontology_framework.adapters.csv_adapter import load_csv_sources  # noqa: E402
from ontology_framework.metrics.engine import MetricEngine  # noqa: E402
from ontology_framework.ontology.loader import load_ontology  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def engine():
    o = load_ontology(ROOT / "templates/retail/ontology.yaml")
    return MetricEngine(o, load_csv_sources(o, ROOT / "examples/retail"))


def test_revenue_metric(engine):
    assert engine.execute("Revenue")["value"] == 15200


def test_metric_name_is_case_insensitive(engine):
    assert engine.execute("revenue")["value"] == 15200


def test_filtered_revenue(engine):
    assert engine.execute("Revenue", [{"property": "total", "operator": ">", "value": 3000}])["value"] == 12700


def test_numeric_filter_value_given_as_text(engine):
    assert engine.execute("Revenue", [{"property": "total", "operator": ">", "value": "3000"}])["value"] == 12700


def test_date_filter(engine):
    r = engine.execute("Revenue", [{"property": "date", "operator": ">=", "value": "2026-01-10"}])
    assert r["value"] == 7700  # O003 (3500) + O004 (4200)


def test_multiple_filters_and_contains(engine):
    r = engine.execute("Revenue", [{"property": "total", "operator": "<", "value": 5000},
                                   {"property": "customer_id", "operator": "contains", "value": "c00"}])
    assert r["value"] == 10200  # O002 2500 + O003 3500 + O004 4200


def test_filter_matching_nothing_gives_none(engine):
    assert engine.execute("Revenue", [{"property": "total", "operator": ">", "value": 10**9}])["value"] is None


@pytest.mark.parametrize("bad,message", [
    ({"property": "colour", "operator": "=", "value": "x"}, "not defined on 'Order'"),
    ({"property": "total", "operator": "; DROP TABLE x", "value": 1}, "Unsupported filter operator"),
    ({"property": 'total" OR 1=1 --', "operator": "=", "value": 1}, "not defined"),
    ({"property": "total", "operator": ">", "value": "abc"}, "not a number"),
    ({"property": "date", "operator": ">", "value": "not-a-date"}, "not a valid date"),
    ("total>3", "must be an object"),
])
def test_unsafe_or_invalid_filters_are_rejected(engine, bad, message):
    with pytest.raises(ValueError, match=message):
        engine.execute("Revenue", [bad])


def test_unknown_metric(engine):
    with pytest.raises(ValueError, match="Unknown metric"):
        engine.execute("Profit")


def test_count_metrics_on_other_domains():
    for domain, metric, expected in (("healthcare", "AppointmentCount", 7), ("education", "EnrollmentCount", 8)):
        o = load_ontology(ROOT / f"templates/{domain}/ontology.yaml")
        assert MetricEngine(o, load_csv_sources(o, ROOT / f"examples/{domain}")).execute(metric)["value"] == expected
