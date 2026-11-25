from .resolver import TermResolver
from .pathfinder import PathFinder

class AnswerabilityChecker:
    def __init__(self, ontology):
        self.ontology = ontology
        self.resolver = TermResolver(ontology)
        self.pathfinder = PathFinder(ontology)

    def check(self, concepts: list[str], metric: str | None = None):
        resolved = [self.resolver.resolve(c) for c in concepts]
        unresolved = [r["input"] for r in resolved if r["type"] != "concept"]
        if unresolved:
            return {"status": "NOT_ANSWERABLE", "reason": "Unknown concept(s).", "unresolved": unresolved}
        canonical = [r["canonical"] for r in resolved]
        paths = []
        for a, b in zip(canonical, canonical[1:]):
            path = self.pathfinder.find_path(a, b)
            if path is None:
                return {"status": "NOT_ANSWERABLE", "reason": f"No relationship path between {a} and {b}.", "paths": paths}
            paths.append(path)
        if metric:
            metric_result = self.resolver.resolve(metric)
            if metric_result["type"] != "metric":
                return {"status": "NOT_ANSWERABLE", "reason": f"Metric '{metric}' is not defined."}
        return {"status": "ANSWERABLE", "reason": "All requested concepts are defined and connected.", "paths": paths}
