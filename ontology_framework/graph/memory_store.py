from .store import GraphStore

class MemoryGraphStore(GraphStore):
    def __init__(self):
        self.nodes: dict[tuple[str, str], dict] = {}
        self.edges: list[dict] = []

    def add_node(self, concept, node_id, properties):
        ref = (concept, str(node_id))
        if ref in self.nodes:
            raise ValueError(f"Duplicate node: {concept}:{node_id}")
        self.nodes[ref] = {**properties, "concept": concept, "id": str(node_id)}

    def add_edge(self, relationship, from_ref, to_ref, properties=None):
        if from_ref not in self.nodes:
            raise KeyError(f"Source node does not exist: {from_ref}")
        if to_ref not in self.nodes:
            raise KeyError(f"Target node does not exist: {to_ref}")
        self.edges.append({"relationship": relationship, "from": from_ref, "to": to_ref, "properties": properties or {}})

    def get_node(self, concept, node_id):
        node = self.nodes.get((concept, str(node_id)))
        return dict(node) if node else None

    def get_nodes(self, concept=None):
        return [dict(n) for n in self.nodes.values() if concept is None or n["concept"] == concept]

    def get_edges(self, relationship=None):
        return [dict(e) for e in self.edges if relationship is None or e["relationship"] == relationship]

    def get_related_nodes(self, concept, node_id, relationship=None, direction="out"):
        if direction not in {"out", "in", "both"}:
            raise ValueError("direction must be 'out', 'in' or 'both'")
        ref = (concept, str(node_id))
        found = []
        for edge in self.edges:
            if relationship and edge["relationship"] != relationship:
                continue
            if direction in {"out", "both"} and edge["from"] == ref:
                found.append(self.get_node(*edge["to"]))
            if direction in {"in", "both"} and edge["to"] == ref:
                found.append(self.get_node(*edge["from"]))
        return [n for n in found if n is not None]

    def summary(self):
        return {"node_count": len(self.nodes), "edge_count": len(self.edges),
                "concept_counts": {c: sum(1 for n in self.nodes.values() if n["concept"] == c)
                                   for c in sorted({n["concept"] for n in self.nodes.values()})}}
