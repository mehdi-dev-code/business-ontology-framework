from pathlib import Path
from ontology_framework.ontology.loader import load_ontology
from ontology_framework.semantic.resolver import TermResolver
from ontology_framework.semantic.pathfinder import PathFinder
from ontology_framework.semantic.answerability import AnswerabilityChecker

ROOT = Path(__file__).resolve().parents[1]

def test_alias_resolution():
    o = load_ontology(ROOT / "templates/retail/ontology.yaml")
    assert TermResolver(o).resolve("buyer")["canonical"] == "Customer"

def test_path_finder():
    o = load_ontology(ROOT / "templates/retail/ontology.yaml")
    path = PathFinder(o).find_path("Customer", "Order")
    assert path["concepts"] == ["Customer", "Order"]

def test_answerability():
    o = load_ontology(ROOT / "templates/retail/ontology.yaml")
    assert AnswerabilityChecker(o).check(["Customer", "Order"])["status"] == "ANSWERABLE"
