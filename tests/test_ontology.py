from pathlib import Path

import pytest

from ontology_framework.ontology.loader import load_ontology
from ontology_framework.ontology.validator import assert_valid_ontology, validate_ontology

ROOT = Path(__file__).resolve().parents[1]
DOMAINS = ["retail", "healthcare", "education"]


@pytest.fixture
def retail():
    return load_ontology(ROOT / "templates/retail/ontology.yaml")


@pytest.mark.parametrize("domain", DOMAINS)
def test_every_template_is_valid(domain):
    assert validate_ontology(load_ontology(ROOT / f"templates/{domain}/ontology.yaml")) == []


def test_unknown_relationship_concept_is_reported(retail):
    retail.relationships[0].from_concept = "Unknown"
    assert any("unknown source concept" in e for e in validate_ontology(retail))


def test_error_message_uses_real_newlines(retail):
    retail.relationships[0].from_concept = "Unknown"
    with pytest.raises(ValueError) as exc:
        assert_valid_ontology(retail)
    assert "\\n" not in str(exc.value)
    assert "\n- " in str(exc.value)


def test_duplicate_and_missing_key_are_reported(retail):
    retail.concepts[0].properties[1].key = True  # two keys on Customer
    retail.concepts[1].properties.append(retail.concepts[1].properties[0].model_copy())  # duplicate property
    errors = validate_ontology(retail)
    assert any("exactly one key" in e for e in errors)
    assert any("duplicate property" in e for e in errors)


def test_term_shared_by_two_definitions_is_reported(retail):
    retail.metrics[0].synonyms.append("buyer")  # 'buyer' already means Customer
    assert any("'buyer' is used by more than one" in e for e in validate_ontology(retail))


def test_metric_rules(retail):
    retail.metrics[0].property = "customer_id"  # SUM on a string
    assert any("non-numeric" in e for e in validate_ontology(retail))
    retail.metrics[0].property = "missing"
    assert any("requires a valid property" in e for e in validate_ontology(retail))


def test_join_type_mismatch_is_reported(retail):
    retail.concepts[1].properties[1].type = "integer"  # Order.customer_id vs Customer.id (string)
    assert any("different types" in e for e in validate_ontology(retail))


def test_unknown_yaml_field_is_rejected(tmp_path):
    f = tmp_path / "o.yaml"
    f.write_text("ontology: x\nconcepts: []\nunexpected: 1\n")
    with pytest.raises(Exception):
        load_ontology(f)


def test_missing_ontology_file():
    with pytest.raises(FileNotFoundError):
        load_ontology(ROOT / "nope.yaml")
