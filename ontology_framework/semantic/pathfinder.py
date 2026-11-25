from collections import deque

class PathFinder:
    def __init__(self, ontology):
        self.adjacency = {}
        for rel in ontology.relationships:
            self.adjacency.setdefault(rel.from_concept, []).append((rel.to_concept, rel.name, "out"))
            self.adjacency.setdefault(rel.to_concept, []).append((rel.from_concept, rel.name, "in"))

    def find_path(self, start: str, end: str):
        if start == end:
            return {"concepts": [start], "relationships": []}
        queue = deque([(start, [start], [])])
        visited = {start}
        while queue:
            current, nodes, relationships = queue.popleft()
            for neighbor, rel, direction in self.adjacency.get(current, []):
                if neighbor in visited:
                    continue
                new_nodes = nodes + [neighbor]
                new_rels = relationships + [{"relationship": rel, "direction": direction}]
                if neighbor == end:
                    return {"concepts": new_nodes, "relationships": new_rels}
                visited.add(neighbor)
                queue.append((neighbor, new_nodes, new_rels))
        return None
