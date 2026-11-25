from ..query.planner import PlanningError, QueryPlanner
from .pathfinder import PathFinder
from .resolver import TermResolver


class AnswerabilityChecker:
    """Decide whether the ontology can describe a question made of business terms.

    Terms may be concepts, properties ("region", "Customer.region"), relationships or metrics.
    Every concept the terms touch (a property belongs to its concept, a metric to the concept it
    aggregates) must be connected by declared relationships.

    Status values: ANSWERABLE, NOT_ANSWERABLE, AMBIGUOUS (ask the user to clarify).
    ``executable_by_metric_engine`` says whether the metric engine can run it: the query planner must find
    an unambiguous relationship path from the metric's concept to every concept a property belongs to.
    ``query_paths`` shows the join path and whether the property can also be used to group the metric.
    """

    def __init__(self, ontology):
        self.ontology = ontology
        self.resolver = TermResolver(ontology)
        self.pathfinder = PathFinder(ontology)
        self.planner = QueryPlanner(ontology)
        self.metrics = {m.name: m for m in ontology.metrics}
        self.relationships = {r.name: r for r in ontology.relationships}

    def check(self, terms: list[str], metric: str | None = None) -> dict:
        if not terms and not metric:
            return {"status": "NOT_ANSWERABLE", "reason": "No terms were given."}

        resolved, unresolved, ambiguous = [], [], []
        needed: list[str] = []
        property_concepts: set[str] = set()
        metric_names: list[str] = []

        def need(concept: str) -> None:
            if concept not in needed:
                needed.append(concept)

        inputs = [(t, None) for t in terms]
        if metric:
            inputs.append((metric, ["metric"]))
        for term, kinds in inputs:
            r = self.resolver.resolve(term, kinds)
            resolved.append({"input": term, "type": r["type"], "canonical": r["canonical"], "match": r["match"]})
            if r["type"] is None:
                unresolved.append(term)
            elif r["type"] == "ambiguous":
                ambiguous.append({"input": term, "candidates": r["candidates"]})
            elif r["type"] == "concept":
                need(r["canonical"])
            elif r["type"] == "property":
                concept = r["canonical"].split(".", 1)[0]
                need(concept)
                property_concepts.add(concept)
            elif r["type"] == "metric":
                metric_names.append(r["canonical"])
                need(self.metrics[r["canonical"]].concept)
            elif r["type"] == "relationship":
                rel = self.relationships[r["canonical"]]
                need(rel.from_concept)
                need(rel.to_concept)

        if unresolved:
            what = "Metric" if metric and unresolved == [metric] else "Term(s)"
            return {"status": "NOT_ANSWERABLE", "reason": f"{what} not defined in the ontology.",
                    "unresolved": unresolved, "resolved": resolved}
        if ambiguous:
            return {"status": "AMBIGUOUS", "reason": "A term matches more than one definition; ask the user which is meant.",
                    "ambiguous": ambiguous, "resolved": resolved}

        paths = []
        for other in needed[1:]:
            path = self.pathfinder.find_path(needed[0], other)
            if path is None:
                return {"status": "NOT_ANSWERABLE", "reason": f"No relationship path between {needed[0]} and {other}.",
                        "paths": paths, "resolved": resolved}
            paths.append(path)

        result = {"status": "ANSWERABLE", "reason": "All requested terms are defined and their concepts are connected.",
                  "concepts": needed, "paths": paths, "resolved": resolved}
        if metric_names:
            query_paths, problems = [], []
            for name in metric_names:
                base = self.metrics[name].concept
                for concept in sorted(c for c in property_concepts if c != base):
                    try:
                        path = self.planner.resolve_path(base, concept)
                    except PlanningError as exc:
                        problems.append(f"{name} / {concept}: {exc}")
                        continue
                    query_paths.append({"metric": name, "concept": concept, "path": path.describe(),
                                        "can_filter": True, "can_group_by": path.to_one})
            result["executable_by_metric_engine"] = not problems
            if query_paths:
                result["query_paths"] = query_paths
            if problems:
                result["note"] = "The metric engine cannot combine these concepts: " + " ".join(problems)
        return result
