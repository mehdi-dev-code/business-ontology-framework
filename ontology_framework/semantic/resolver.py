from rapidfuzz import fuzz, process


class TermResolver:
    """Resolve a business term to a canonical concept, property, relationship or metric.

    Resolution order: exact match on names/synonyms (also "Concept.property" and "concept property"),
    then fuzzy match. If one term points at several definitions (for example the property ``id``
    exists on every concept) the result has ``type == "ambiguous"`` and lists the ``candidates``
    instead of silently picking one.
    """

    def __init__(self, ontology, threshold: int = 85):
        self.threshold = threshold
        self.lookup: dict[str, list[tuple[str, str]]] = {}

        for concept in ontology.concepts:
            self._add(concept.name, "concept", concept.name)
            for alias in concept.synonyms:
                self._add(alias, "concept", concept.name)
            for prop in concept.properties:
                canonical = f"{concept.name}.{prop.name}"
                for term in [prop.name, *prop.synonyms]:
                    self._add(term, "property", canonical)
                    self._add(f"{concept.name}.{term}", "property", canonical)
                    self._add(f"{concept.name} {term}", "property", canonical)
        for rel in ontology.relationships:
            for term in [rel.name, *rel.synonyms]:
                self._add(term, "relationship", rel.name)
        for metric in ontology.metrics:
            for term in [metric.name, *metric.synonyms]:
                self._add(term, "metric", metric.name)
                # Metric synonyms are scoped to the metric: "total sales" -> Revenue.

    def _add(self, term: str, kind: str, canonical: str) -> None:
        entry = (kind, canonical)
        bucket = self.lookup.setdefault(term.strip().lower(), [])
        if entry not in bucket:
            bucket.append(entry)

    def resolve(self, term: str, kinds: list[str] | None = None) -> dict:
        key = term.strip().lower()
        candidates, match, score = self.lookup.get(key), "exact", 100
        if candidates is None:
            best = process.extractOne(key, list(self.lookup.keys()), scorer=fuzz.ratio)
            if best and best[1] >= self.threshold:
                candidates, match, score = self.lookup[best[0]], "fuzzy", best[1]
        if candidates and kinds:
            candidates = [c for c in candidates if c[0] in kinds]
        if not candidates:
            return {"input": term, "type": None, "canonical": None, "match": "unresolved", "score": 0}
        if len(candidates) == 1:
            kind, canonical = candidates[0]
            return {"input": term, "type": kind, "canonical": canonical, "match": match, "score": score}
        return {"input": term, "type": "ambiguous", "canonical": None, "match": match, "score": score,
                "candidates": [{"type": k, "canonical": c} for k, c in candidates]}
