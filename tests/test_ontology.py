from pathlib import Path
from ontology_framework.ontology.loader import load_ontology
from ontology_framework.ontology.validator import validate_ontology

ROOT = Path(__file__).resolve().parents[1]

def test_retail_ontology_valid():
    ontology = load_ontology(ROOT / "templates/retail/ontology.yaml")
    assert validate_ontology(ontology) == []

def test_unknown_relationship_concept_is_reported():
    ontology = load_ontology(ROOT / "templates/retail/ontology.yaml")
    ontology.relationships[0].from_concept = "Unknown"
    assert any("unknown source concept" in e for e in validate_ontology(ontology))
