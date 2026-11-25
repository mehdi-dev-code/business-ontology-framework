import json
from pathlib import Path
from fastmcp import FastMCP
from ..ontology.loader import load_ontology
from ..ontology.validator import assert_valid_ontology
from ..adapters.csv_adapter import load_csv_sources
from ..graph.builder import GraphBuilder
from ..semantic.resolver import TermResolver
from ..semantic.pathfinder import PathFinder
from ..semantic.answerability import AnswerabilityChecker
from ..metrics.engine import MetricEngine

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ONTOLOGY_PATH = PROJECT_ROOT / "templates" / "retail" / "ontology.yaml"
DATA_DIR = PROJECT_ROOT / "examples" / "retail"

ontology = load_ontology(ONTOLOGY_PATH)
assert_valid_ontology(ontology)
frames = load_csv_sources(ontology, DATA_DIR)
store = GraphBuilder(ontology).build({name: df.to_dict(orient="records") for name, df in frames.items()})
resolver = TermResolver(ontology)
pathfinder = PathFinder(ontology)
checker = AnswerabilityChecker(ontology)
metrics = MetricEngine(ontology, frames)

mcp = FastMCP("Business Ontology Framework")

@mcp.tool()
def get_ontology_overview() -> dict:
    """Return ontology name, version, concept, relationship and metric names."""
    return {"ontology": ontology.ontology, "version": ontology.version,
            "concepts": [c.name for c in ontology.concepts],
            "relationships": [r.name for r in ontology.relationships],
            "metrics": [m.name for m in ontology.metrics]}

@mcp.tool()
def list_concepts() -> list[dict]:
    """List concepts with descriptions and property names."""
    return [{"name": c.name, "description": c.description, "properties": [p.name for p in c.properties]}
            for c in ontology.concepts]

@mcp.tool()
def search_concepts(term: str) -> dict:
    """Resolve a business term to a canonical ontology term."""
    return resolver.resolve(term)

@mcp.tool()
def get_concept(concept_name: str) -> dict:
    """Get a concept definition and its properties."""
    result = resolver.resolve(concept_name)
    if result["type"] != "concept":
        return {"error": "Concept not found", "resolution": result}
    c = next(c for c in ontology.concepts if c.name == result["canonical"])
    return c.model_dump()

@mcp.tool()
def get_relationships(concept_name: str | None = None) -> list[dict]:
    """List relationships, optionally filtered by a concept."""
    rels = ontology.relationships
    if concept_name:
        rels = [r for r in rels if concept_name in {r.from_concept, r.to_concept}]
    return [r.model_dump() for r in rels]

@mcp.tool()
def find_path(start_concept: str, end_concept: str):
    """Find the shortest declared relationship path between two concepts."""
    return pathfinder.find_path(start_concept, end_concept)

@mcp.tool()
def get_metric(metric_name: str, filters_json: str = "[]") -> dict:
    """Execute a defined metric with JSON filters; only declared properties/operators are accepted."""
    filters = json.loads(filters_json)
    if not isinstance(filters, list):
        raise ValueError("filters_json must encode a JSON list")
    return metrics.execute(metric_name, filters)

@mcp.tool()
def check_answerable(concepts_json: str, metric: str = "") -> dict:
    """Check whether requested concepts are defined and connected."""
    concepts = json.loads(concepts_json)
    if not isinstance(concepts, list):
        raise ValueError("concepts_json must encode a JSON list")
    return checker.check(concepts, metric or None)

@mcp.tool()
def query_graph(concept_name: str, node_id: str, direction: str = "out") -> list[dict]:
    """Traverse one node's directly related nodes."""
    resolved = resolver.resolve(concept_name)
    if resolved["type"] != "concept":
        raise ValueError("Unknown concept")
    return store.get_related_nodes(resolved["canonical"], node_id, direction=direction)

def main():
    mcp.run()

if __name__ == "__main__":
    main()
