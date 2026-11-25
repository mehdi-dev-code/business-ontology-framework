from pathlib import Path
import yaml
from .models import OntologyDefinition

def load_ontology(path: str | Path) -> OntologyDefinition:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"Ontology file not found: {path}")
    with path.open("r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    return OntologyDefinition.model_validate(raw)
