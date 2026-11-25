from ..ontology.models import OntologyDefinition
from .memory_store import MemoryGraphStore

class GraphBuilder:
    def __init__(self, ontology: OntologyDefinition):
        self.ontology = ontology

    def build(self, records: dict[str, list[dict]], store=None):
        store = store or MemoryGraphStore()
        concepts = {c.name: c for c in self.ontology.concepts}
        indexes: dict[str, dict[str, str]] = {}
        prepared: dict[str, list[dict]] = {}

        for name, concept in concepts.items():
            rows = records.get(name, [])
            key_props = [p.name for p in concept.properties if p.key]
            if len(key_props) != 1:
                raise ValueError(f"Concept '{name}' must have exactly one key property.")
            key = key_props[0]
            index = {}
            for row in rows:
                if key not in row or row[key] is None:
                    raise ValueError(f"Record for '{name}' is missing key '{key}'.")
                node_id = str(row[key])
                if node_id in index:
                    raise ValueError(f"Duplicate key '{node_id}' in concept '{name}'.")
                index[node_id] = node_id
            indexes[name] = index
            prepared[name] = rows

        pending_edges = []
        for rel in self.ontology.relationships:
            source_rows = prepared.get(rel.from_concept, [])
            target_rows = prepared.get(rel.to_concept, [])
            for source in source_rows:
                source_value = str(source.get(rel.join.from_property))
                for target in target_rows:
                    if str(target.get(rel.join.to_property)) == source_value:
                        source_key = next(p.name for p in concepts[rel.from_concept].properties if p.key)
                        target_key = next(p.name for p in concepts[rel.to_concept].properties if p.key)
                        pending_edges.append((rel.name,
                            (rel.from_concept, str(source[source_key])),
                            (rel.to_concept, str(target[target_key]))))

        # Validate the full graph before mutating the store.
        for name, rows in prepared.items():
            for row in rows:
                key = next(p.name for p in concepts[name].properties if p.key)
                if (name, str(row[key])) in store.nodes:
                    raise ValueError(f"Node already exists in store: {name}:{row[key]}")
        for _, a, b in pending_edges:
            if (a not in store.nodes and a[0] not in prepared) or (b not in store.nodes and b[0] not in prepared):
                raise ValueError("Relationship references an unknown concept.")

        for name, rows in prepared.items():
            key = next(p.name for p in concepts[name].properties if p.key)
            for row in rows:
                store.add_node(name, row[key], dict(row))
        for relationship, a, b in pending_edges:
            store.add_edge(relationship, a, b)
        return store
