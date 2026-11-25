from rapidfuzz import process, fuzz

class TermResolver:
    def __init__(self, ontology, threshold: int = 85):
        self.threshold = threshold
        self.lookup = {}
        for concept in ontology.concepts:
            self.lookup[concept.name.lower()] = ("concept", concept.name)
            for alias in concept.synonyms:
                self.lookup[alias.lower()] = ("concept", concept.name)
            for prop in concept.properties:
                self.lookup[prop.name.lower()] = ("property", f"{concept.name}.{prop.name}")
                for alias in prop.synonyms:
                    self.lookup[alias.lower()] = ("property", f"{concept.name}.{prop.name}")
        for rel in ontology.relationships:
            self.lookup[rel.name.lower()] = ("relationship", rel.name)
            for alias in rel.synonyms:
                self.lookup[alias.lower()] = ("relationship", rel.name)
        for metric in ontology.metrics:
            self.lookup[metric.name.lower()] = ("metric", metric.name)
            for alias in metric.synonyms:
                self.lookup[alias.lower()] = ("metric", metric.name)

    def resolve(self, term: str):
        key = term.strip().lower()
        if key in self.lookup:
            kind, canonical = self.lookup[key]
            return {"input": term, "type": kind, "canonical": canonical, "match": "exact", "score": 100}
        match = process.extractOne(key, list(self.lookup.keys()), scorer=fuzz.ratio)
        if match and match[1] >= self.threshold:
            alias = match[0]
            kind, canonical = self.lookup[alias]
            return {"input": term, "type": kind, "canonical": canonical, "match": "fuzzy", "score": match[1]}
        return {"input": term, "type": None, "canonical": None, "match": "unresolved", "score": 0}
