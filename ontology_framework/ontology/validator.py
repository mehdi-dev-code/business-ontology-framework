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

    if not ontology.concepts:
        errors.append("Ontology must define at least one concept.")

    # Concepts, relationships and metrics share one vocabulary: a term (name or synonym)
    # must not point at two different things, or agents cannot resolve it reliably.
    # (Property names may repeat across concepts; the resolver reports those as ambiguous.)
    owners: dict[str, set[str]] = {}
    for kind, items in (("concept", ontology.concepts), ("relationship", ontology.relationships),
                        ("metric", ontology.metrics)):
        for item in items:
            for term in [item.name, *item.synonyms]:
                owners.setdefault(term.strip().lower(), set()).add(f"{kind} '{item.name}'")
    for term, who in sorted(owners.items()):
        if len(who) > 1:
            errors.append(f"Term '{term}' is used by more than one definition: {', '.join(sorted(who))}.")

    concepts = {c.name: c for c in ontology.concepts}
    for concept in ontology.concepts:
        prop_names = [p.name for p in concept.properties]
        for name, count in Counter(prop_names).items():
            if count > 1:
                errors.append(f"Concept '{concept.name}' has duplicate property '{name}'.")
        if "concept" in prop_names:
            errors.append(f"Concept '{concept.name}' uses the reserved property name 'concept'.")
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
        props = {p.name: p for p in concepts[metric.concept].properties}
        if metric.aggregation == "COUNT":
            if metric.property and metric.property not in props:
                errors.append(f"Metric '{metric.name}' references unknown property '{metric.property}' on '{metric.concept}'.")
            continue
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
        raise ValueError("Ontology validation failed:\n- " + "\n- ".join(errors))
