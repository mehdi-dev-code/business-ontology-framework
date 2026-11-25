import math
from collections import Counter

from ..ontology.models import OntologyDefinition
from .memory_store import MemoryGraphStore


def _norm(value):
    """Comparable join value; None/NaN mean 'no value' and never match anything."""
    if value is None:
        return None
    if isinstance(value, float):
        if math.isnan(value):
            return None
        if value.is_integer():
            return str(int(value))
    return str(value)


def _examples(values, limit: int = 3) -> str:
    shown = ", ".join(repr(v) for v in sorted(values)[:limit])
    return shown + (", ..." if len(values) > limit else "")


class GraphBuilder:
    """Build a graph from records. Relationship edges are created by joining on the declared properties.

    Rows without a join value never match. After building, ``self.warnings`` lists data problems:
    values that point at nothing (broken references) and join values that repeat on the side that
    the declared cardinality says is "one". With ``strict=True`` these raise instead.
    """

    def __init__(self, ontology: OntologyDefinition):
        self.ontology = ontology
        self.warnings: list[str] = []

    def build(self, records: dict[str, list[dict]], store=None, strict: bool = False):
        self.warnings = []
        store = store or MemoryGraphStore()
        concepts = {c.name: c for c in self.ontology.concepts}
        key_of: dict[str, str] = {}
        prepared: dict[str, list[dict]] = {}

        for name, concept in concepts.items():
            key_props = [p.name for p in concept.properties if p.key]
            if len(key_props) != 1:
                raise ValueError(f"Concept '{name}' must have exactly one key property.")
            key = key_of[name] = key_props[0]
            seen = set()
            for row in records.get(name, []):
                if key not in row or row[key] is None:
                    raise ValueError(f"Record for '{name}' is missing key '{key}'.")
                node_id = str(row[key])
                if node_id in seen:
                    raise ValueError(f"Duplicate key '{node_id}' in concept '{name}'.")
                seen.add(node_id)
                if (name, node_id) in store.nodes:
                    raise ValueError(f"Node already exists in store: {name}:{node_id}")
            prepared[name] = records.get(name, [])

        pending_edges = []
        for rel in self.ontology.relationships:
            a_prop, b_prop = rel.join.from_property, rel.join.to_property
            targets_by_value: dict[str, list[str]] = {}
            for row in prepared[rel.to_concept]:
                v = _norm(row.get(b_prop))
                if v is not None:
                    targets_by_value.setdefault(v, []).append(str(row[key_of[rel.to_concept]]))
            source_values = {_norm(r.get(a_prop)) for r in prepared[rel.from_concept]} - {None}
            for row in prepared[rel.from_concept]:
                v = _norm(row.get(a_prop))
                for target_id in targets_by_value.get(v, []) if v is not None else []:
                    pending_edges.append((rel.name, (rel.from_concept, str(row[key_of[rel.from_concept]])),
                                          (rel.to_concept, target_id)))
            self._check_relationship(rel, source_values, set(targets_by_value), prepared)

        if strict and self.warnings:
            raise ValueError("Data integrity problems:\n- " + "\n- ".join(self.warnings))

        for name, rows in prepared.items():
            for row in rows:
                store.add_node(name, row[key_of[name]], dict(row))
        for relationship, a, b in pending_edges:
            store.add_edge(relationship, a, b)
        return store

    def _check_relationship(self, rel, source_values, target_values, prepared) -> None:
        many_to = rel.cardinality in {"one-to-many", "one-to-one"}    # target rows must reference a source
        many_from = rel.cardinality in {"many-to-one", "one-to-one"}  # source rows must reference a target
        a_prop, b_prop = rel.join.from_property, rel.join.to_property
        if many_to:
            orphans = {v for r in prepared[rel.to_concept] if (v := _norm(r.get(b_prop))) is not None} - source_values
            if orphans:
                self.warnings.append(f"{rel.name}: {len(orphans)} {rel.to_concept}.{b_prop} value(s) match no "
                                     f"{rel.from_concept}.{a_prop} (e.g. {_examples(orphans)}).")
        if many_from:
            orphans = {v for r in prepared[rel.from_concept] if (v := _norm(r.get(a_prop))) is not None} - target_values
            if orphans:
                self.warnings.append(f"{rel.name}: {len(orphans)} {rel.from_concept}.{a_prop} value(s) match no "
                                     f"{rel.to_concept}.{b_prop} (e.g. {_examples(orphans)}).")
        for side, concept, prop, applies in (("from", rel.from_concept, a_prop, many_to),
                                             ("to", rel.to_concept, b_prop, many_from)):
            if not applies:
                continue  # that side may legitimately repeat
            values = [v for r in prepared[concept] if (v := _norm(r.get(prop))) is not None]
            dupes = {v for v, n in Counter(values).items() if n > 1}
            if dupes:
                self.warnings.append(f"{rel.name}: {concept}.{prop} is the 'one' side of a {rel.cardinality} "
                                     f"relationship but repeats {_examples(dupes)}.")
