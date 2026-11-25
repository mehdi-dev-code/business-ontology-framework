# Ontology authoring guide

Each ontology YAML contains:

- `ontology`, `version`
- `concepts`: business entities and their properties
- `relationships`: directed joins between concepts
- `metrics`: named aggregations
- `mappings`: CSV filename for each concept

Each concept must have exactly one property marked `key: true`. Every property listed in the ontology must exist as a column in its mapped CSV. Join properties must have the same declared type. `SUM` and `AVG` require numeric properties. `COUNT` counts rows and does not require a property.

Relationship `from` and `to` indicate traversal direction, not necessarily business ownership.
