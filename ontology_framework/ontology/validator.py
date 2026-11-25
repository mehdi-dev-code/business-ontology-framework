from collections import Counter
from .models import OntologyDefinition

def validate_ontology(ontology: OntologyDefinition) -> list[str]:
    errors: list[str] = []
    concept_names = [c.name for c in ontology.concepts]
    relationship_names = [r.name for r in ontology.relationships]
    metric_names = [m.name for m in ontology.metrics]

    for label, names in [("concept", concept_names), ("relationship", relationship_names), ("metric", metric_names)]:
        for name, count in Counter(names).items():
            if count > 1:
                errors.append(f"Duplicate {label} name: '{name}'.")

    concepts = {c.name: c for c in ontology.concepts}
    for concept in ontology.concepts:
        prop_names = [p.name for p in concept.properties]
        for name, count in Counter(prop_names).items():
            if count > 1:
                errors.append(f"Concept '{concept.name}' has duplicate property '{name}'.")
        keys = [p for p in concept.properties if p.key]
        if len(keys) != 1:
            errors.append(f"Concept '{concept.name}' must define exactly one key property; found {len(keys)}.")

    for rel in ontology.relationships:
        if rel.from_concept not in concepts:
            errors.append(f"Relationship '{rel.name}' references unknown source concept '{rel.from_concept}'.")
            continue
        if rel.to_concept not in concepts:
            errors.append(f"Relationship '{rel.name}' references unknown target concept '{rel.to_concept}'.")
            continue
        source_props = {p.name: p for p in concepts[rel.from_concept].properties}
        target_props = {p.name: p for p in concepts[rel.to_concept].properties}
        a, b = rel.join.from_property, rel.join.to_property
        if a not in source_props:
            errors.append(f"Relationship '{rel.name}' source property '{a}' does not exist.")
        if b not in target_props:
            errors.append(f"Relationship '{rel.name}' target property '{b}' does not exist.")
        if a in source_props and b in target_props and source_props[a].type != target_props[b].type:
            errors.append(f"Relationship '{rel.name}' join properties have different types.")

    for metric in ontology.metrics:
        if metric.concept not in concepts:
            errors.append(f"Metric '{metric.name}' references unknown concept '{metric.concept}'.")
            continue
        if metric.aggregation == "COUNT":
            continue
        props = {p.name: p for p in concepts[metric.concept].properties}
        if not metric.property or metric.property not in props:
            errors.append(f"Metric '{metric.name}' requires a valid property on '{metric.concept}'.")
        elif metric.aggregation in {"SUM", "AVG"} and props[metric.property].type not in {"integer", "number"}:
            errors.append(f"Metric '{metric.name}' uses {metric.aggregation} on a non-numeric property.")

    for concept_name in ontology.mappings:
        if concept_name not in concepts:
            errors.append(f"Mapping references unknown concept '{concept_name}'.")
    return errors

def assert_valid_ontology(ontology: OntologyDefinition) -> None:
    errors = validate_ontology(ontology)
    if errors:
        raise ValueError("Ontology validation failed:\\n- " + "\\n- ".join(errors))
