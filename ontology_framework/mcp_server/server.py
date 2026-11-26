"""MCP server. All logic lives in OntologyService; this module only registers tools.

Choose the domain with --ontology/--data, or the ONTOLOGY_PATH / ONTOLOGY_DATA_DIR environment
variables. Without either, the retail example is served.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Any

from fastmcp import FastMCP

from ..service import OntologyService, parse_json_list

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ONTOLOGY = PROJECT_ROOT / "templates" / "retail" / "ontology.yaml"
DEFAULT_DATA = PROJECT_ROOT / "examples" / "retail"


def create_server(service: OntologyService) -> FastMCP:
    mcp = FastMCP("Business Ontology Framework")

    @mcp.tool()
    def get_ontology_overview() -> dict:
        """Return ontology name, version, concept, relationship and metric names, graph size and data warnings."""
        return service.overview()

    @mcp.tool()
    def list_concepts() -> list[dict]:
        """List concepts with descriptions, synonyms and property names."""
        return service.list_concepts()

    @mcp.tool()
    def list_metrics() -> list[dict]:
        """List executable metrics, the properties of their own concept, and the properties of related
        concepts (with the join path) that can be used to filter or group them."""
        return service.list_metrics()

    @mcp.tool()
    def search_concepts(term: str) -> dict:
        """Resolve a business term to a canonical concept, property, relationship or metric (reports ambiguity)."""
        return service.search_concepts(term)

    @mcp.tool()
    def get_concept(concept_name: str) -> dict:
        """Get a concept definition and its properties (synonyms accepted)."""
        return service.get_concept(concept_name)

    @mcp.tool()
    def get_relationships(concept_name: str | None = None) -> Any:
        """List relationships, optionally only those touching a concept (synonyms accepted)."""
        return service.get_relationships(concept_name)

    @mcp.tool()
    def find_path(start_concept: str, end_concept: str) -> dict:
        """Find the shortest declared relationship path between two concepts (synonyms accepted)."""
        return service.find_path(start_concept, end_concept)

    @mcp.tool()
    def get_metric(metric_name: str, filters_json: str = "[]",
                   group_by: list[str | dict[str, Any]] | str | None = None, explain_only: bool = False) -> dict:
        """Execute a defined metric, optionally across related concepts. The ontology's relationships are used
        to find the joins automatically; nothing is hard-coded.
        filters_json is a JSON list like [{"property": "Customer.region", "operator": "=", "value": "Punjab"}]
        (property may be qualified with its concept, or be a synonym; operators: = != > >= < <= contains in;
        "in" takes a list of values). Filters that go through the same related concept must hold for the same
        row of it. group_by is a list such as ["Customer.region"] (a JSON list as text is also accepted).
        If the planner reports that several equally short paths exist, add "via": ["RELATIONSHIP"] to the
        filter (or {"property": ..., "via": [...]} to group_by). The result includes a `plan` that explains
        the joins used; explain_only=true returns only the plan without running the query."""
        return service.get_metric(metric_name, parse_json_list(filters_json, "filters_json"), group_by, explain_only)

    @mcp.tool()
    def check_answerable(concepts_json: str, metric: str = "") -> dict:
        """Check whether a question is covered by the ontology. Pass individual terms, not a whole sentence:
        concepts_json is a JSON list of terms (concepts, properties such as "region", relationships or
        metrics); metric is optional. The result says whether get_metric can execute it and which join
        path it would use."""
        return service.check_answerable(parse_json_list(concepts_json, "concepts_json"), metric or None)

    @mcp.tool()
    def query_graph(concept_name: str, node_id: str, direction: str = "out", relationship: str = "") -> Any:
        """List the nodes directly related to one node. direction is out, in or both."""
        return service.query_graph(concept_name, node_id, direction, relationship or None)

    return mcp


def build_service(argv: list[str] | None = None) -> OntologyService:
    ap = argparse.ArgumentParser(description="Business Ontology Framework MCP server (stdio)")
    ap.add_argument("--ontology", default=os.environ.get("ONTOLOGY_PATH", str(DEFAULT_ONTOLOGY)))
    ap.add_argument("--data", default=os.environ.get("ONTOLOGY_DATA_DIR", str(DEFAULT_DATA)))
    ap.add_argument("--strict", action="store_true", help="refuse to start if the data has broken references")
    args = ap.parse_args(argv)
    return OntologyService.from_paths(args.ontology, args.data, strict=args.strict)


def main(argv: list[str] | None = None) -> None:
    create_server(build_service(argv)).run()


if __name__ == "__main__":
    main()
