from pathlib import Path
from ontology_framework.ontology.loader import load_ontology
from ontology_framework.adapters.csv_adapter import load_csv_sources
from ontology_framework.metrics.engine import MetricEngine

ROOT = Path(__file__).resolve().parents[1]

def test_revenue_metric():
    o = load_ontology(ROOT / "templates/retail/ontology.yaml")
    frames = load_csv_sources(o, ROOT / "examples/retail")
    result = MetricEngine(o, frames).execute("Revenue")
    assert result["value"] == 15200

def test_filtered_revenue():
    o = load_ontology(ROOT / "templates/retail/ontology.yaml")
    frames = load_csv_sources(o, ROOT / "examples/retail")
    # Filters are restricted to properties on the metric's concept (Order).
    result = MetricEngine(o, frames).execute("Revenue", [{"property": "total", "operator": ">", "value": 3000}])
    assert result["value"] == 12700
