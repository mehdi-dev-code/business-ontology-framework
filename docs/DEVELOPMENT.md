# Development notes

## Core contracts

- Ontology files describe domain concepts and relationships, not application-specific agent prompts.
- CSV adapter returns one pandas DataFrame per mapped concept.
- Graph node identity is `(concept_name, key_value)`.
- Relationship direction follows YAML `from` → `to`.
- Metric definitions are allowlisted; filters must use properties declared on the metric's concept.
- MCP tools expose read-only ontology and graph operations.

## Extending the framework

Implement new adapters that return the same `{concept_name: DataFrame}` structure. For persistent graph storage, implement `GraphStore`. Keep metric execution parameterized and restrict all identifiers/operators to ontology allowlists.

## Known limitations in v1

- Relationship join construction uses in-memory matching and is suitable for demo-sized datasets, not large-scale graph construction.
- Metric filters currently apply only to columns on the metric's own concept. Cross-concept metric filters require a semantic query planner and SQL join generation.
- The `cardinality` declaration is metadata; runtime cardinality enforcement is not implemented yet.
- Fuzzy resolution may return a near match. Applications should present confidence and request clarification when ambiguous.
- The MCP server demo is configured for the retail sample. Change its ontology/data paths or add environment-based configuration to serve another domain.
