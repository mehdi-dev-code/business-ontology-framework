"""Everything an agent can ask, as plain Python. The MCP server only wraps these methods, so the logic
can be tested without an MCP client and reused from other front ends."""
from __future__ import annotations

import json
from pathlib import Path

from .adapters.csv_adapter import frames_to_records, load_csv_sources
from .graph.builder import GraphBuilder
from .metrics.engine import MetricEngine
from .ontology.loader import load_ontology
from .ontology.validator import assert_valid_ontology
from .semantic.answerability import AnswerabilityChecker
from .semantic.pathfinder import PathFinder
from .semantic.resolver import TermResolver


def parse_json_list(text: str, name: str) -> list:
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{name} must be valid JSON: {exc}") from None
    if not isinstance(value, list):
        raise ValueError(f"{name} must encode a JSON list")
    return value


def normalise_group_by(value) -> list | None:
    """group_by may arrive as a list or, from clients that send everything as text, a JSON list."""
    if isinstance(value, str):
        value = parse_json_list(value, "group_by")
    return value or None


class OntologyService:
    def __init__(self, ontology, frames, strict: bool = False):
        assert_valid_ontology(ontology)
        self.ontology = ontology
        self.frames = frames
        builder = GraphBuilder(ontology)
        self.store = builder.build(frames_to_records(frames), strict=strict)
        self.warnings = builder.warnings
        self.resolver = TermResolver(ontology)
        self.pathfinder = PathFinder(ontology)
        self.checker = AnswerabilityChecker(ontology)
        self.metrics = MetricEngine(ontology, frames)

    @classmethod
    def from_paths(cls, ontology_path, data_dir, strict: bool = False) -> "OntologyService":
        ontology = load_ontology(ontology_path)
        assert_valid_ontology(ontology)
        return cls(ontology, load_csv_sources(ontology, Path(data_dir)), strict=strict)

    # ---- helpers -------------------------------------------------------------------------
    def _concept(self, term: str):
        """Resolve a term to a concept name (a property resolves to the concept that owns it)."""
        r = self.resolver.resolve(term, kinds=["concept", "property"])
        if r["type"] == "concept":
            return r["canonical"], None
        if r["type"] == "property":
            return r["canonical"].split(".", 1)[0], None
        if r["type"] == "ambiguous":
            return None, {"error": f"'{term}' is ambiguous.", "candidates": r["candidates"]}
        return None, {"error": f"'{term}' is not a concept in this ontology.",
                      "concepts": [c.name for c in self.ontology.concepts]}

    # ---- tools ---------------------------------------------------------------------------
    def overview(self) -> dict:
        return {"ontology": self.ontology.ontology, "version": self.ontology.version,
                "concepts": [c.name for c in self.ontology.concepts],
                "relationships": [r.name for r in self.ontology.relationships],
                "metrics": [m.name for m in self.ontology.metrics],
                "graph": self.store.summary(), "data_warnings": self.warnings}

    def list_concepts(self) -> list[dict]:
        return [{"name": c.name, "description": c.description, "synonyms": c.synonyms,
                 "properties": [p.name for p in c.properties]} for c in self.ontology.concepts]

    def list_metrics(self) -> list[dict]:
        concepts = {c.name: c for c in self.ontology.concepts}
        return [{"name": m.name, "description": m.description, "synonyms": m.synonyms, "concept": m.concept,
                 "aggregation": m.aggregation, "property": m.property,
                 "filterable_properties": [p.name for p in concepts[m.concept].properties],
                 "related_properties": self._related_properties(m.concept)}
                for m in self.ontology.metrics]

    def _related_properties(self, base: str) -> list[dict]:
        """Properties of other concepts the planner can reach from ``base``, with the path and whether
        they can also be used for group_by."""
        out = []
        for concept in self.ontology.concepts:
            if concept.name == base:
                continue
            try:
                path = self.metrics.planner.resolve_path(base, concept.name)
            except ValueError:
                continue
            out.append({"concept": concept.name, "path": path.describe(), "can_group_by": path.to_one,
                        "properties": [p.name for p in concept.properties]})
        return out

    def search_concepts(self, term: str) -> dict:
        return self.resolver.resolve(term)

    def get_concept(self, concept_name: str) -> dict:
        r = self.resolver.resolve(concept_name, kinds=["concept"])
        if r["type"] != "concept":
            return {"error": "Concept not found", "resolution": r}
        return next(c for c in self.ontology.concepts if c.name == r["canonical"]).model_dump()

    def get_relationships(self, concept_name: str | None = None) -> list[dict] | dict:
        rels = self.ontology.relationships
        if concept_name:
            concept, error = self._concept(concept_name)
            if error:
                return error
            rels = [r for r in rels if concept in {r.from_concept, r.to_concept}]
        return [r.model_dump() for r in rels]

    def find_path(self, start_concept: str, end_concept: str) -> dict:
        start, error = self._concept(start_concept)
        if error:
            return error
        end, error = self._concept(end_concept)
        if error:
            return error
        path = self.pathfinder.find_path(start, end)
        if path is None:
            return {"found": False, "start": start, "end": end,
                    "reason": f"No declared relationship path between {start} and {end}."}
        return {"found": True, "start": start, "end": end, **path}

    def get_metric(self, metric_name: str, filters: list | None = None, group_by: list | None = None,
                   explain_only: bool = False) -> dict:
        r = self.resolver.resolve(metric_name, kinds=["metric"])
        if r["type"] != "metric":
            return {"error": f"'{metric_name}' is not a metric in this ontology.",
                    "metrics": [m.name for m in self.ontology.metrics]}
        try:
            group_by = normalise_group_by(group_by)
            if explain_only:  # show how the question would be answered, without running it
                plan = self.metrics.plan(r["canonical"], filters or [], group_by)
                return {"metric": plan.metric.name, "plan": plan.to_dict()}
            return self.metrics.execute(r["canonical"], filters or [], group_by)
        except ValueError as exc:
            return {"error": str(exc)}

    def check_answerable(self, terms: list, metric: str | None = None) -> dict:
        return self.checker.check([str(t) for t in terms], metric or None)

    def query_graph(self, concept_name: str, node_id: str, direction: str = "out",
                    relationship: str | None = None) -> list[dict] | dict:
        concept, error = self._concept(concept_name)
        if error:
            return error
        if direction not in {"out", "in", "both"}:
            return {"error": "direction must be 'out', 'in' or 'both'"}
        if relationship:
            r = self.resolver.resolve(relationship, kinds=["relationship"])
            if r["type"] != "relationship":
                return {"error": f"'{relationship}' is not a relationship in this ontology."}
            relationship = r["canonical"]
        if self.store.get_node(concept, node_id) is None:
            return {"error": f"No {concept} with id '{node_id}'."}
        return self.store.get_related_nodes(concept, node_id, relationship=relationship, direction=direction)
